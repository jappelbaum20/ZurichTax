# Goal evidence

One row per bullet of `docs/ACCEPTANCE.md` (G1 to G14), in the order of that file. Status is `met`, `partly` or
`not met`. A test id is `file::Class::test`; a row with no test says what was checked by hand. Every test id in this
file is checked to exist by `tests/test_goals.py::GoalEvidenceTests::test_every_test_id_exists`.

Limits that apply to every row that touches a tax figure: the 2025 pack and all added claim files are status
`candidate` (the independent source review was not repeated), so figures are provisional and the filing gate is
blocked until a review is recorded. All 123 online screen-map fields are unverified. The real-Notion walk-through has
not been run: Notion is proven against the fake connector only. Linux ran once in WSL without the PDF cache (18 skips).

| Goal | Bullet | File | Test id | Status | Reason |
| --- | --- | --- | --- | --- | --- |
| G1 | 0 failures on Windows and Linux | whole suite | full runs, see `BUILD_STATUS.md` | partly | Windows: full suite with the PDF cache. Linux (WSL Ubuntu, Python 3.14, no pytest, no Poppler, no PDF cache): 628 tests OK, 18 skipped, because the source-byte tests need the PDF cache and `pdftotext`. CI has not run |
| G1 | Skips only for the PDF cache, message names the variable | `tests/test_goals.py` | `tests/test_goals.py::G1Tests::test_every_skip_message_names_the_variable` | met | with the cache set there are 0 skips |
| G1 | `.gitattributes` pins line endings | `.gitattributes` | `tests/test_goals.py::G1Tests::test_gitattributes_pins_lf` | met | |
| G1 | No `.yaml` file holds JSON | repository | `tests/test_goals.py::G1Tests::test_no_yaml_file_holds_json` | met | |
| G1 | No hard-coded 2025 in `tools/` | `tools/` | `tests/test_goals.py::G1Tests::test_no_hard_coded_tax_year_in_tools` | met | literal grep plus an AST check of integers 2020 to 2040 |
| G1 | One lean CI workflow | `.github/workflows/tests.yml` | `tests/test_goals.py::G1Tests::test_one_lean_ci_workflow` | met | the workflow itself has never run |
| G1 | Status documents state what was run | `BUILD_STATUS.md`, `REVIEW.md`, `RELEASE_CHECKLIST.md` | none (read by hand) | met | no automated check of the wording |
| G1 | Tests that need `pdftotext` say so when they skip | `tests/*.py` | `tests/test_goals.py::G1Tests::test_a_skip_that_needs_pdftotext_says_where_to_get_it` | met | the dependency stays (it reads the official PDF bytes); the skip names Poppler and how to get it |
| G2 | Year-specific files live in `rules/<year>/` | `rules/2025/`, `tools/year_pack.py` | `tests/test_year_packs.py::LoaderTests::test_find_pack_list_years_and_read_status` | met | |
| G2 | `onboard_year` finds guide and forms on official domains, pins hashes, drafts a candidate, writes a change report | `tools/onboard_year.py` | `tests/test_year_packs.py::OnboardingTests::test_change_report_lists_changed_new_and_removed` | partly | tested on local fixtures only; never run against the live site |
| G2 | Official hosts only | `tools/onboard_year.py` | `tests/test_year_packs.py::OnboardingTests::test_only_official_hosts_are_accepted` | met | |
| G2 | Reviewed allows figures | `tools/year_pack.py` | `tests/test_year_packs.py::StatusBehaviourTests::test_reviewed_allows_figures` | met | the shipped 2025 pack is not reviewed |
| G2 | Candidate labels figures provisional and blocks filing | `tools/journey.py` | `tests/test_end_to_end.py::TwentyTwentyFiveTests::test_candidate_pack_blocks_the_filing_gate_but_not_the_work` | met | |
| G2 | Missing: documents and master data only, says when to return | `tools/journey.py` | `tests/test_year_packs.py::StatusBehaviourTests::test_missing_produces_no_figures_and_says_when_to_return` | met | |
| G2 | Tests cover all three statuses with a synthetic 2026 pack | `tests/test_end_to_end.py` | `tests/test_end_to_end.py::TwentyTwentyFiveTests::test_first_start_to_archive_with_interruption_then_2026` | met | 2026 missing, then candidate |
| G2 | Source order and claim tier | `rules/2025/*.json` | `tests/test_withholding.py::ClaimTests::test_every_claim_has_tier_page_hash_and_a_german_quote` | met | covers the withholding and comparison claims; older claims carry a tier field |
| G2 | Reviewed needs a receipt (reviewer, date, scope) whose hashes match the files; an edited status line is not enough | `tools/year_pack.py` | `tests/test_record_review.py::EditedStatusTests::test_an_edited_status_line_alone_does_not_make_a_pack_reviewed` | met | a changed file demotes the pack again; the main receipt is checked, not only the claim files |
| G2 | The filing gate follows the receipt | `tools/year_pack.py` | `tests/test_record_review.py::EditedStatusTests::test_the_filing_gate_stays_closed_for_an_edited_status_line` | met |  |
| G2 | `record_review` refuses when findings are open | `tools/record_review.py` | `tests/test_record_review.py::RecordReviewTests::test_open_findings_are_refused_and_nothing_is_written` | met | the tool records a review; it does not perform one |
| G2 | A full review is recorded in one command and opens the pack | `tools/record_review.py` | `tests/test_record_review.py::RecordReviewTests::test_a_full_review_in_one_command_makes_the_pack_reviewed` | met | the 2025 pack is still candidate: no independent review exists |
| G2 | Onboarding carries every claim file and the screen map as candidate and unverified | `tools/onboard_year.py` | `tests/test_year_packs.py::OnboardingTests::test_every_claim_file_the_screen_map_and_the_catalogue_baseline_are_carried` | met | also puts the document catalogue baseline in the pack |
| G2 | An identical guide reports 0 changed claims on Windows (UTF-8 text, normalised) | `tools/onboard_year.py` | `tests/test_year_packs.py::CatalogueAndTextTests::test_an_identical_guide_reports_no_changed_claim` | met | skips without the PDF cache and `pdftotext`; a mock test covers the UTF-8 reading |
| G3 | State saved after every answer and document change | `tools/run_session.py` | `tests/test_run_session.py::ResumeTests::test_reload_after_every_step_gives_identical_state` | met | |
| G3 | "Where you left off" card has year, step n of N, done, missing and who, one next action | `tools/run_session.py` | `tests/test_run_session.py::CardTests::test_card_structure_and_plain_language_at_every_step` | met | |
| G3 | Five interruptions give identical state, no question repeated | `tools/run_session.py` | `tests/test_run_session.py::ResumeTests::test_interrupting_at_five_points_matches_an_uninterrupted_run` | met | |
| G3 | Mid-intake the next action is the next unanswered question | `tools/run_session.py` | `tests/test_run_session.py::CardTests::test_mid_intake_the_next_action_is_the_next_question_not_a_document` | met |  |
| G4 | Two backends share a schema, round trip, migrate local to Notion | `tools/storage/` | `tests/test_storage.py::RoundTripTests::test_backends_give_identical_exports` | partly | Notion side tested against the fake connector only |
| G4 | First start asks about Notion, gives steps, verifies the connection, creates the vault in one step | `tools/setup_flow.py` | `tests/test_setup_flow.py::VaultCreationTests::test_notion_vault_is_created_in_one_step_after_a_connection_test` | partly | fake connector only |
| G4 | Never asks for a password or token | `tools/setup_flow.py` | `tests/test_setup_flow.py::TextTests::test_no_secret_is_requested` | met | |
| G4 | Consent screen; identifier choice store, masked, local | `tools/setup_flow.py` | `tests/test_setup_flow.py::IdentifierTests::test_each_choice_for_each_group_in_both_backends` | met | |
| G4 | Declining Notion works end to end | `tools/journey.py` | `tests/test_end_to_end.py::TwentyTwentyFiveTests::test_first_start_to_archive_with_interruption_then_2026` | met | local backend |
| G4 | Notion bridge: requests queue, next/result/status commands, tool mapping per adapter, replay after interruption | `tools/storage/notion_bridge.py`, `adapters/*/NOTION-BRIDGE.md` | `tests/test_notion_bridge.py::ReplayTests::test_a_task_survives_an_interruption_at_every_request` | partly | tested with a scripted assistant only; never run with a real Notion tool. Suits replayable tasks (vault creation, migration), not a whole journey |
| G4 | The same setup and round-trip tests pass through the queue | `tools/storage/notion_bridge.py` | `tests/test_notion_bridge.py::SetupTasksThroughTheBridge::test_moving_a_local_vault_to_notion` | partly | fake connector behind the queue |
| G4 | Every operation has a tool mapping in the code and in all three adapters | `adapters/*/NOTION-BRIDGE.md` | `tests/test_notion_bridge.py::MappingDocumentationTests::test_every_operation_has_a_tool_mapping_in_the_code_and_in_every_adapter` | met | mapping not yet confirmed against a live connector |
| G5 | Vault has the databases, created by the skill | `tools/storage/notion_backend.py` | `tests/test_notion_backend.py::SetupTests::test_one_step_creates_page_seven_databases_relations_and_views` | partly | seven databases (adds Confirmations to the six listed); fake connector only |
| G5 | Each database has a readable saved view | `tools/storage/notion_backend.py` | `tests/test_notion_backend.py::MappingTests::test_every_database_has_a_plain_saved_view_and_year_views_exist` | partly | views exist in the fake; not seen in real Notion |
| G6 | "Confirm for N" view with Still correct and Changed | `tools/yearly_confirmation.py` | `tests/test_yearly_confirmation.py::BackendCase::test_list_has_every_item_and_every_carried_answer_and_nothing_is_ticked` | met | memory, local and fake Notion |
| G6 | Only confirmed items become facts; changes version; ended not deleted | `tools/yearly_confirmation.py` | `tests/test_yearly_confirmation.py::BackendCase::test_address_change_and_closed_account` | met | |
| G6 | Stable facts pre-filled 100%, events asked together, nothing carried silently, measured share | `tools/yearly_confirmation.py` | `tests/test_yearly_confirmation.py::BackendCase::test_g6_every_applicable_stable_fact_is_prefilled_and_confirmable` | met | |
| G7 | Triage of at most 10 questions sorts the case; out of scope gives reason | `tools/triage.py` | `tests/test_triage.py::TriageTests::test_out_of_scope_gives_reason_and_what_to_do` | met | |
| G7 | One topic at a time, plain language, example, reason, not sure, choices, progress | `tools/intake_logic.py` | `tests/test_intake_v2.py::BankV2Tests::test_every_question_is_guided` | met | choice interface use depends on the host; adapters say so |
| G7 | Only relevant sections asked | `tools/intake_logic.py` | `tests/test_intake_v2.py::BankV2Tests::test_simple_cases_get_fewer_questions_than_complex` | met | |
| G7 | Master data collected | `tools/intake_logic.py` | `tests/test_goals.py::G7Tests::test_master_data_questions_exist` | met | |
| G7 | No internal terms in user text | `tests/test_user_text.py` | `tests/test_user_text.py::UserTextTests::test_question_texts` | met | extended to archive, journey and module 10 texts |
| G7 | Every error, gate and blocked message in the journey is plain language | `tools/journey.py` | `tests/test_user_text.py::UserTextTests::test_every_message_the_journey_can_show_is_plain` | met | texts collected from the code, so a new message is checked too |
| G8 | Catalogue entries have all required fields | `tools/document_checklist.py` | `tests/test_goals.py::G8Tests::test_every_catalogue_entry_has_all_eight_fields` | met | |
| G8 | Checklist built from answers, grouped, with status; recurring pre-listed | `tools/document_checklist.py` | `tests/test_document_checklist.py::ChecklistTests::test_recurring_documents_are_prelisted_from_last_year` | met | |
| G9 | Comparisons return options, CHF, tax effect, recommendation, reason | `tools/comparisons/` | `tests/test_comparisons.py::ProfessionalTests::test_tax_effect_single_zurich` | met | figures provisional |
| G9 | All listed comparisons exist | `tools/comparisons/` | `tests/test_comparisons.py::MissingClaimTests::test_every_comparison_is_covered` | met | |
| G9 | Tax estimate from pinned tariffs with marginal rate | `tools/tax_estimate.py` | `tests/test_tax_estimate.py::CantonTests::test_single_100000_zurich` | partly | tariffs are candidate claims |
| G9 | Every number traces to a claim; missing claim gives "cannot quantify yet" | `tools/comparisons/_core.py` | `tests/test_comparisons.py::MissingClaimTests::test_missing_claim_gives_cannot_quantify_yet` | met | |
| G9 | Estimate without a tariff says "cannot quantify yet" with a reason | `tools/journey.py` | `tests/test_end_to_end.py::MissingTariffTests::test_a_missing_tariff_gives_cannot_quantify_yet_not_an_error` | met |  |
| G9 | Complex answers switch on the matching comparison | `tools/comparisons/triggers.py` | `tests/test_comparisons.py::TriggerTests::test_switch_values` | met | |
| G9 | Hand-checked cases, including home office versus commute | `tests/test_comparisons.py` | `tests/test_comparisons.py::HomeOfficeTests::test_household_where_home_office_competes_with_commute_and_meals` | met | |
| G10 | Vault holds per-field figures, choices, estimate, assessment, final bill, filing date, lessons, reminders | `tools/archive.py` | `tests/test_archive.py::OutputTests::test_every_backend_holds_the_same_outputs` | met | local, memory and fake Notion; real Notion not run |
| G10 | Assessment and final bill recorded later, with variance, filed figures unchanged | `tools/archive.py` | `tests/test_archive.py::OutputTests::test_assessment_and_final_bill_months_later_keep_the_filed_figure` | met | |
| G10 | Read-only local pack with checksum manifest; nothing reaches Notion | `tools/archive.py` | `tests/test_archive.py::PackTests::test_pack_is_complete_read_only_and_checksummed` | met | |
| G10 | Entry sheet shows the German label and form code, no internal keys | `tools/journey.py` | `tests/test_end_to_end.py::TwentyTwentyFiveTests::test_candidate_pack_blocks_the_filing_gate_but_not_the_work` | met | form codes come from the screen map, which is unverified |
| G11 | Taxpayer logs in and submits personally; no credentials asked, stored or typed | `tools/form_filler.py`, `tools/journey.py` | `tests/test_goals.py::G11Tests::test_no_code_path_asks_for_or_types_credentials` | met | also `tests/test_journey.py::NoSubmitTests::test_the_runner_has_no_submit_and_no_login` and `tests/test_form_filler.py::FillTests::test_driver_has_no_submit` |
| G11 | Three approvals enforced | `tools/journey.py` | `tests/test_journey.py::ApprovalTests::test_no_later_step_starts_before_each_of_the_three_approvals` | met | a changed file cancels an approval |
| G11 | Checks are code checks plus an optional second reviewer pass | `tools/journey.py`, `AGENTS.md` | `tests/test_adapters.py::AdapterTests::test_the_checks_are_described_as_what_they_are` | partly | the checks are deterministic code, not an independent reviewer; a host with a real second reviewer can pass one. The documents make no claim of independence |
| G11 | Text in documents cannot change rules, scope or approvals | `tools/journey.py` | `tests/test_journey.py::TextInDocumentsTests::test_instructions_inside_answers_and_sources_are_only_data` | met | |
| G11 | Privacy pre-commit check on Windows and Linux | `tools/privacy_scan.py` | `tests/test_privacy_scan.py` (real commits with the hook) | met | Windows suite run; on Linux (WSL) the hook installed and blocked a staged Swiss AHV number with a real commit attempt |
| G11 | Disclaimer present and short | `README.md` | `tests/test_adapters.py::AdapterTests::test_readme_quick_start_is_one_page_with_a_short_disclaimer` | met | |
| G12 | Fictional household 2025 first start to archive, then synthetic 2026 with a changed address and a closed account, local backend | `tests/test_end_to_end.py` | `tests/test_end_to_end.py::TwentyTwentyFiveTests::test_first_start_to_archive_with_interruption_then_2026` | partly | runs on a reviewed copy of the 2025 pack as a test double; with the real candidate pack the run stops at the filing gate (tested) |
| G12 | Walk-through against real Notion with fictional data and evidence | `docs/NOTION-WALKTHROUGH.md` | none | not met | script written, status "not yet run"; needs a Notion workspace |
| G12 | Adapters updated | `adapters/` | `tests/test_adapters.py::AdapterTests::test_adapters_describe_the_v2_journey` | partly | text and packaging checked; no fresh-platform run |
| G12 | README quick start fits on one page | `README.md` | `tests/test_adapters.py::AdapterTests::test_readme_quick_start_is_one_page_with_a_short_disclaimer` | met | |
| G13 | Intake establishes the withholding facts | `tools/intake_logic.py` | `tests/test_intake_v2.py::BankV2Tests::test_withholding_intake_collects_facts_only` | met | |
| G13 | Tariff letter follows civil status (B, C only with a matching status) | `tools/withholding/routes.py` | `tests/test_withholding.py::RouteTests::test_tariff_letters_by_civil_status` | met | consistent and inconsistent code and status pairs |
| G13 | Route decided and explained from pinned sources, with deadlines and binding effect | `tools/withholding/routes.py` | `tests/test_withholding.py::RouteTests::test_over_the_limit_is_mandatory_and_binds_later_years` | partly | claims are candidate, not independently reviewed |
| G13 | Voluntary route compares in CHF with the G9 estimate and says when it costs more | `tools/withholding/compare.py` | `tests/test_withholding.py::ComparisonTests::test_request_does_not_pay_off` | partly | tariff claims are candidate |
| G13 | Withheld tax credited once | `tools/withholding/` | `tests/test_withholding.py::CreditTests::test_withheld_tax_is_credited_exactly_once` | met | |
| G13 | Relevant optimisations covered where an official source supports them, else advisor | `tools/withholding/` | `tests/test_withholding.py::SuggestionTests::test_every_claim_exists_and_every_trigger_uses_a_real_question` | partly | sources unreviewed; open interpretations in `rules/2025/REVIEW-QUEUE.md` |
| G13 | Hand-checked cases: under, over, voluntary pays, voluntary does not, permit change | `tests/test_withholding.py` | `tests/test_withholding.py::RouteTests::test_household_whose_permit_changed_during_the_year` | met | the other four cases are the neighbouring tests in the same file |
| G14 | Fills the online return in the taxpayer's own browser after approval | `tools/form_filler.py` | `tests/test_form_filler.py::FillTests::test_full_fill_reads_back_equal_and_never_submits` | partly | proven on the local mock only; no live form, no host browser tool run |
| G14 | Screen map with form code, figure, how to reach; verified or unverified | `rules/2025/screen-map.json` | `tests/test_form_filler.py::ScreenMapTests::test_map_covers_every_paper_field_and_is_honest_about_verification` | partly | all 123 fields unverified |
| G14 | Shows entries before typing; reads back after each screen; mismatch stops | `tools/form_filler.py` | `tests/test_form_filler.py::FillTests::test_mismatch_stops_the_run_and_names_the_field` | met | |
| G14 | Fills only approved figures; stops when the form differs from the map | `tools/form_filler.py` | `tests/test_form_filler.py::FillTests::test_changed_form_stops_before_typing` | met | |
| G14 | Never submits; upload needs its own confirmation | `tools/form_filler.py` | `tests/test_form_filler.py::FillTests::test_upload_needs_separate_explicit_confirmation` | met | |
| G14 | Dry-run mode | `tools/form_filler.py` | `tests/test_form_filler.py::PlanTests::test_dry_run_is_plain_and_complete` | met | |
| G14 | Local mock proves fill, read-back, mismatch stop, no submit | `tools/mock_online_form.py` | `tests/test_form_filler.py::MockPageTests::test_pages_are_generated_from_the_map` | met | |
| G14 | Entry guide where no browser tool exists | `tools/form_filler.py` | `tests/test_form_filler.py::PlanTests::test_entry_guide_follows_screen_order` | met | |

## Not met or partly met, in short

Not met: the real-Notion walk-through (G12). Partly: Linux with the PDF cache (G1); live year onboarding (G2); everything that
depends on Notion being real (G4, G5, G10, G12); candidate claims for tariffs, comparisons and withholding (G9, G13);
an independent second reviewer for the silent checks (G11); the adapters on a fresh platform (G12); the live online
form (G14).
