"""Build the plugin upload from the same committed materials as the standalone skill."""
import argparse
from pathlib import Path
from subprocess import check_output
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


MANIFESTS = {
    "chatgpt": ("plugin.json", ".codex-plugin/plugin.json"),
    "claude": (".claude-plugin/plugin.json",),
}


def build_plugin(skill_path: Path, plugin_path: Path, host: str) -> None:
    with ZipFile(skill_path) as skill, ZipFile(plugin_path, "w") as plugin:
        revision = skill.comment.decode("ascii")
        plugin.comment = skill.comment
        for name in MANIFESTS[host]:
            data = check_output(["git", "show", f"{revision}:{name}"])
            plugin.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
        for member in skill.infolist():
            info = ZipInfo("skills/" + member.filename, member.date_time)
            info.create_system = member.create_system
            info.external_attr = member.external_attr
            plugin.writestr(info, skill.read(member), compress_type=member.compress_type)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("skill", type=Path)
    parser.add_argument("plugin", type=Path)
    parser.add_argument("host", choices=MANIFESTS)
    args = parser.parse_args()
    build_plugin(args.skill, args.plugin, args.host)
