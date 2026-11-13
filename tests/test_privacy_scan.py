"""Exercise the guardrail through real isolated Git commits."""

from __future__ import annotations

import contextlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE / "tests"))
from tool_finder import SH  # noqa: E402


def synthetic_ahv() -> str:
    # Generate a check digit for invented data without storing a literal value.
    stem = "756" + "1234" + "5678" + "9"
    total = sum(int(char) * (1 if index % 2 == 0 else 3)
                for index, char in enumerate(stem))
    digits = stem + str((-total) % 10)
    return ".".join((digits[:3], digits[3:7], digits[7:11], digits[11:]))


def synthetic_iban() -> str:
    # Compute ISO 13616 check digits for an invented Swiss account.
    bban = "00000" + "12345" + "67890" + "12"
    check = 98 - (int(bban + "1217" + "00") % 97)
    compact = "CH" + f"{check:02}" + bban
    return " ".join(compact[index:index + 4] for index in range(0, len(compact), 4))


def synthetic_account() -> str:
    return "US bank account" + " number: " + "12" + "345" + "678" + "901"


def synthetic_email() -> str:
    return "person" + "@" + "sample" + ".com"


class Sandbox:
    def __init__(self, root: Path):
        self.root = root
        self.env = dict(os.environ)
        self.env["GIT_CONFIG_NOSYSTEM"] = "1"
        self.env["GIT_CONFIG_GLOBAL"] = os.devnull
        self.git("init", "-q")
        self.git("config", "user.name", "Synthetic Test")
        self.git("config", "user.email", "tests" + "@" + "example.invalid")
        (root / "tools").mkdir()
        (root / ".githooks").mkdir()
        for name in ("privacy_scan.py", "install-hooks.sh"):
            shutil.copy2(SOURCE / "tools" / name, root / "tools" / name)
        shutil.copy2(SOURCE / ".githooks" / "pre-commit", root / ".githooks" / "pre-commit")
        shutil.copy2(SOURCE / ".gitignore", root / ".gitignore")

    def run(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        if args and args[0] == "sh" and SH:
            args = (SH, *args[1:])               # the shell Git for Windows ships, when none is on PATH
        return subprocess.run(args, cwd=cwd or self.root, env=self.env,
                              text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def git(self, *args: str) -> subprocess.CompletedProcess[str]:
        result = self.run("git", *args)
        if result.returncode:
            raise AssertionError(f"Git command {args[0]} failed: {result.stderr}")
        return result

    def install(self) -> None:
        result = self.run("sh", "./tools/install-hooks.sh")
        if result.returncode:
            raise AssertionError(f"Hook installation failed: {result.stderr}")

    def stage(self, relative: str, content: str | bytes) -> None:
        data = content if isinstance(content, bytes) else content.encode("utf-8")
        target = self.root / relative
        try:
            if os.name == "nt" and any(ch in '<>:"|?*' or ord(ch) < 32 for ch in relative):
                raise OSError("name not representable on this platform")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        except OSError:
            # Some platforms (Windows) cannot hold names with control
            # characters; index the entry directly so the hook still sees it.
            blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=self.root,
                                  env=self.env, input=data, stdout=subprocess.PIPE,
                                  check=True).stdout.decode().strip()
            self.git("-c", "core.protectNTFS=false", "update-index", "--add", "--cacheinfo", f"100644,{blob},{relative}")
            return
        self.git("add", "-f", "--", relative)

    def commit(self) -> subprocess.CompletedProcess[str]:
        return self.run("git", "commit", "-m", "Synthetic test commit")


@contextlib.contextmanager
def sandbox():
    with tempfile.TemporaryDirectory(prefix="tax-guardrail-test-") as directory:
        yield Sandbox(Path(directory))


class DigestTests(unittest.TestCase):
    def test_a_sha256_digest_is_not_an_iban_but_a_real_iban_beside_it_is(self):
        sys.path.insert(0, str(SOURCE / "tools"))
        from privacy_scan import identifier_kinds
        digest = "ee52" + "b11d6b8f7a399ff189fd9256058e8b406dca47ec01048779b7028d20" + "abcd"  # 64 hex digits, starts like an IBAN
        self.assertEqual(len(digest), 64)
        self.assertNotIn("IBAN", identifier_kinds('"sha256": "' + digest + '"'))
        self.assertIn("IBAN", identifier_kinds('"sha256": "' + digest + '" ' + synthetic_iban()))


@unittest.skipUnless(SH, "needs a POSIX sh to install and run the hook (Windows: Git for Windows, its usr/bin/sh.exe is found next to git.exe; Linux: sh)")
class RealCommitTests(unittest.TestCase):
    def test_real_commits_block_every_identifier_even_in_examples(self):
        examples = (
            (synthetic_ahv(), "AHV number"),
            (synthetic_iban(), "IBAN"),
            (synthetic_account(), "account or routing number"),
            (synthetic_email(), "email address"),
        )
        for location in ("notes/case.txt", "examples/fictional-2025/case.txt"):
            for value, category in examples:
                with self.subTest(location=location, category=category), sandbox() as repo:
                    repo.install()
                    repo.stage(location, value + "\n")
                    # A clean worktree must not hide a bad staged blob.
                    (repo.root / location).write_text("clean worktree\n", encoding="utf-8")
                    result = repo.commit()
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(category, result.stderr)
                    self.assertIn("case.txt", result.stderr)
                    self.assertNotIn(value, result.stderr)
                    self.assertNotEqual(repo.run("git", "rev-parse", "--verify", "HEAD").returncode, 0)

    def test_worktree_changes_do_not_taint_a_clean_staged_blob(self):
        with sandbox() as repo:
            repo.install()
            repo.stage("case.txt", "clean staged data\n")
            (repo.root / "case.txt").write_text(synthetic_ahv(), encoding="utf-8")
            result = repo.commit()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(repo.git("show", "HEAD:case.txt").stdout, "clean staged data\n")

    def test_real_commits_block_unicode_and_wrapped_identifiers(self):
        account = synthetic_account().replace(": ", ":\n")
        ahv = synthetic_ahv().replace(".", "\u00a0")
        iban = synthetic_iban().replace(" ", "\n", 1)
        ocr_ahv = synthetic_ahv().replace(".", ".\u202f")
        ocr_iban = synthetic_iban().replace(" ", "\u200b", 1).replace(" ", "\n", 1)
        split_ahv = synthetic_ahv()[:7] + "\u200b" + synthetic_ahv()[7:]
        split_account = synthetic_account().replace(" number:", "\nnumber:").replace(": ", ":\n")
        split_iban = synthetic_iban().replace(" ", "\n", 2)
        blank_account = synthetic_account().replace(": ", ":\n\n")
        blank_ahv = synthetic_ahv().replace(".", "\n\n", 1)
        blank_iban = synthetic_iban().replace(" ", "\n\n", 1)
        wrapped_routing = "Routing" + "\nnumber:\n" + "123" + "456" + "789"
        blank_routing = "Routing" + "\n\nnumber:\n\n" + "123" + "456" + "789"
        values = ((account, "account or routing number"), (ahv, "AHV number"),
                  (iban, "IBAN"), (ocr_ahv, "AHV number"), (ocr_iban, "IBAN"),
                  (split_ahv, "AHV number"), (split_account, "account or routing number"),
                  (split_iban, "IBAN"), (blank_account, "account or routing number"),
                  (blank_ahv, "AHV number"), (blank_iban, "IBAN"),
                  (wrapped_routing, "account or routing number"),
                  (blank_routing, "account or routing number"))
        for location in ("notes/case.txt", "examples/fictional-2025/case.txt"):
            for value, category in values:
                with self.subTest(location=location, category=category), sandbox() as repo:
                    repo.install()
                    repo.stage(location, value + "\n")
                    (repo.root / location).write_text("clean worktree\n", encoding="utf-8")
                    result = repo.commit()
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(category, result.stderr)
                    self.assertIn("case.txt", result.stderr)
                    self.assertNotIn(value, result.stderr)
                    self.assertNotEqual(repo.run("git", "rev-parse", "--verify", "HEAD").returncode, 0)

    def test_wrapped_and_unicode_identifiers_in_paths_are_redacted(self):
        values = ((synthetic_account().replace(": ", ":\n"), "account or routing number"),
                  (synthetic_ahv().replace(".", "\u00a0"), "AHV number"),
                  (synthetic_iban().replace(" ", "\n", 1), "IBAN"),
                  ("CH00" + "0" * 17 + "1", "IBAN"),
                  ("Routing" + "\n\nnumber:\n\n" + "123" + "456" + "789", "account or routing number"))
        for value, category in values:
            with self.subTest(category=category), sandbox() as repo:
                repo.install()
                repo.stage("notes/" + value + ".txt", "ordinary content\n")
                result = repo.commit()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("<redacted path>", result.stderr)
                self.assertIn(category, result.stderr)
                self.assertNotIn(value, result.stderr)

    def test_scanner_preserves_explicit_and_longer_document_boundaries(self):
        for boundary in ("\n\n\n", "\f", "\u2029"):
            values = (synthetic_account().replace(": ", ":" + boundary),
                      synthetic_ahv().replace(".", boundary, 1),
                      synthetic_iban().replace(" ", boundary, 1))
            for value in values:
                with self.subTest(boundary=repr(boundary), kind=values.index(value)), sandbox() as repo:
                    repo.install()
                    repo.stage("notes/case.txt", value + "\n")
                    result = repo.commit()
                    self.assertEqual(result.returncode, 0, result.stderr)

    def test_wrapped_zero_placeholder_is_exact_and_not_a_longer_prefix(self):
        placeholder = "CH00" + "0" * 17
        safe_values = ("CH00\n" + "0" * 17, "CH00\u00a0" + "0" * 17)
        for value in safe_values:
            with self.subTest(kind="exact"), sandbox() as repo:
                repo.install()
                repo.stage("examples/fictional-2025/case.txt", value + "\n")
                result = repo.commit()
                self.assertEqual(result.returncode, 0, result.stderr)
        for value in (placeholder + "\n1", placeholder + "\n\n1", placeholder + "\u00a0" + "1", placeholder + "_1"):
            with self.subTest(kind="extended"), sandbox() as repo:
                repo.install()
                repo.stage("examples/fictional-2025/case.txt", value + "\n")
                result = repo.commit()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("IBAN", result.stderr)

    def test_reserved_email_placeholder_is_not_a_longer_domain_prefix(self):
        placeholder = "fictional" + "@" + "example.invalid"
        for value in (placeholder + "\u00a0" + ".com", placeholder + "\n" + ".com"):
            with self.subTest(kind="extended"), sandbox() as repo:
                repo.install()
                repo.stage("examples/fictional-2025/case.txt", value + "\n")
                result = repo.commit()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("email address", result.stderr)

    def test_contiguous_overlength_iban_is_blocked_inside_and_outside_examples(self):
        zero_placeholder = "CH00" + "0" * 17
        realistic = synthetic_iban().replace(" ", "")
        for location in ("notes/case.txt", "examples/fictional-2025/case.txt"):
            for value in (zero_placeholder + "1", realistic + "1"):
                with self.subTest(location=location), sandbox() as repo:
                    repo.install()
                    repo.stage(location, value + "\n")
                    result = repo.commit()
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("IBAN", result.stderr)
                    self.assertNotIn(value, result.stderr)

    def test_only_explicit_synthetic_placeholders_are_allowed(self):
        with sandbox() as repo:
            repo.install()
            email = "fictional" + "@" + "example.invalid"
            iban = "CH00" + "0" * 17
            repo.stage("examples/fictional-2025/placeholders.txt", email + "\n" + iban + "\n")
            result = repo.commit()
            self.assertEqual(result.returncode, 0, result.stderr)
        with sandbox() as repo:
            repo.install()
            repo.stage("examples/fictional-2025/case.txt", "fictional" + "@" + "other.invalid")
            result = repo.commit()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("email address", result.stderr)
        with sandbox() as repo:
            repo.install()
            repo.stage("examples/fictional-2025/case.txt", "CH00" + "0" * 16 + "1")
            result = repo.commit()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("IBAN", result.stderr)
        with sandbox() as repo:
            repo.install()
            repo.stage("examples/fictional-2025/case.txt", "CH00" + "0" * 17 + " 1")
            result = repo.commit()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("IBAN", result.stderr)

    def test_common_account_and_routing_label_formats_are_blocked(self):
        labels = ("Account #", '"account_number": "', "Routing no. ")
        for label in labels:
            with self.subTest(label=label), sandbox() as repo:
                repo.install()
                repo.stage("case.txt", label + "123" + "456" + "789")
                result = repo.commit()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("account or routing number", result.stderr)

    def test_ocr_email_and_combined_labels_block_real_commits(self):
        plain_email = synthetic_email()
        ocr_values = (
            plain_email.replace("@", "@\u200b"),
            plain_email.replace("@", "\u00a0@"),
            plain_email.replace("sample", "sam\u200bple"),
            plain_email.replace("sample", "sam\u00a0ple"),
            plain_email.replace("@", "\u00a0@\u202f").replace(".", "\u200b.\u00a0"),
            "first" + "\u00a0.\u00a0" + "last" + "\n@\n" + "sample" + " . " + "com",
        )
        number = "123" + "456" + "789"
        account_values = tuple(label + number for label in (
            "Account #: ", "Routing #: ", "Acct # : ", "ABA #:\n",
            "US bank account no.: # ",
        ))
        for location in ("notes/case.txt", "examples/fictional-2025/case.txt"):
            for category, values in (("email address", ocr_values),
                                     ("account or routing number", account_values)):
                for value in values:
                    with self.subTest(location=location, category=category), sandbox() as repo:
                        repo.install()
                        repo.stage(location, value + "\n")
                        (repo.root / location).write_text("clean worktree\n", encoding="utf-8")
                        result = repo.commit()
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn(category, result.stderr)
                        self.assertNotIn(value, result.stderr)
                        self.assertNotEqual(repo.run("git", "rev-parse", "--verify", "HEAD").returncode, 0)

    def test_ocr_email_filename_redacts_original_path(self):
        value = synthetic_email().replace("@", "\u00a0@\u200b").replace("sample", "sam\u200bple")
        with sandbox() as repo:
            repo.install()
            repo.stage("notes/" + value + ".txt", "ordinary content\n")
            result = repo.commit()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("<redacted path>", result.stderr)
            self.assertIn("email address", result.stderr)
            self.assertNotIn(value, result.stderr)

    def test_ocr_reserved_email_allowlist_remains_exact(self):
        placeholder = "fictional" + "\u00a0@\u202f" + "example" + "\u200b.\u00a0" + "invalid"
        for location in ("notes/case.txt", "examples/fictional-2025/case.txt"):
            with self.subTest(location=location, kind="exact"), sandbox() as repo:
                repo.install()
                repo.stage(location, placeholder + "\n")
                result = repo.commit()
                self.assertEqual(result.returncode, 0, result.stderr)
            with self.subTest(location=location, kind="extended"), sandbox() as repo:
                repo.install()
                repo.stage(location, placeholder + "\u00a0.\u200b" + "com\n")
                result = repo.commit()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("email address", result.stderr)

    def test_forced_ignored_private_paths_are_blocked(self):
        paths = (
            "profile/data.yaml", "nested/Documents/data.txt", "OUTPUT/result.txt",
            "private/data.txt", "personal/data.txt", "notes_private_copy.txt",
            "source.PDF", "archive.ZIP",
        )
        for path in paths:
            with self.subTest(path=path), sandbox() as repo:
                repo.install()
                repo.stage(path, "synthetic document\n")
                result = repo.commit()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("private", result.stderr.lower())

    def test_binary_and_symlink_are_blocked(self):
        for value in (b"plain\0binary", b"\xff\xfe\x80"):
            with self.subTest(kind=repr(value)), sandbox() as repo:
                repo.install()
                repo.stage("case.txt", value)
                result = repo.commit()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("binary", result.stderr.lower())
        with sandbox() as repo:
            repo.install()
            (repo.root / "link.txt").symlink_to("target.txt")
            repo.git("add", "--", "link.txt")
            result = repo.commit()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("symlink", result.stderr.lower())

    def test_sensitive_path_is_detected_and_redacted(self):
        with sandbox() as repo:
            repo.install()
            address = synthetic_email()
            repo.stage("notes/" + address + ".txt", "ordinary content\n")
            result = repo.commit()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("<redacted path>", result.stderr)
            self.assertIn("email address", result.stderr)
            self.assertNotIn(address, result.stderr)

    def test_scanner_works_from_subdirectory(self):
        with sandbox() as repo:
            repo.install()
            repo.stage("outside.txt", synthetic_ahv())
            (repo.root / "subdir").mkdir()
            result = repo.run(sys.executable, "../tools/privacy_scan.py", cwd=repo.root / "subdir")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("AHV number", result.stderr)

    def test_installer_does_not_override_existing_hooks(self):
        with sandbox() as repo:
            existing = repo.root / ".git" / "hooks" / "pre-commit"
            existing.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            existing.chmod(0o755)
            result = repo.run("sh", "./tools/install-hooks.sh")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("existing", result.stderr)
            self.assertNotEqual(repo.run("git", "config", "--local", "--get", "core.hooksPath").returncode, 0)
        with sandbox() as repo:
            repo.git("config", "--local", "core.hooksPath", "custom-hooks")
            result = repo.run("sh", "./tools/install-hooks.sh")
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(repo.git("config", "--local", "--get", "core.hooksPath").stdout.strip(), "custom-hooks")


if __name__ == "__main__":
    unittest.main()
