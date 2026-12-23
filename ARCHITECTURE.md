# Architecture

r2 lets people change a website by writing a mail. A language model with a shell reads those mails, so r2 is
designed around one rule:

> **Security comes from construction. Nothing relies on the model refusing a request.**

The code holds a small **frame**: who is writing, what a container can see and reach, what may be published and on
whose consent. Inside that frame the model is free: it leads the conversation, chooses what to do and writes the
mails. The reasons behind each choice are in the [decision records](docs/adr/README.md).

This document describes the components, the trust boundaries, the threat model, the invariants the code enforces
with the test that covers each of them, and the risks that are knowingly left open.

## Components

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/architecture.dark.svg">
  <img alt="Architecture of r2: a front door, zones under users of their own, one door of services per zone, the owner of the sites" src="docs/diagrams/architecture.light.svg">
</picture>

| Component | Runs as | Role |
|---|---|---|
| `agent/r2agent.py` | r2, every minute | Fetches the mailbox, authenticates senders, keeps the threads, runs the model in containers, builds the preprod, sends mails, queues approved commits. Holds the frame. |
| `agent/mail_in.py`, `containers.py`, `research.py`, `watches.py`, `base.py`, `frame.py` | part of the agent | Modules of the agent with a border that a test holds ([ADR-0040](docs/adr/0040-modules-where-there-is-a-border.md)): reading what anybody can send; the zones and what confines a container; web research and its watches; what all of them use; what the frame gives to a power. |
| Work containers | r2-offline, r2-online | Claude Code on a copy of one site, or on the web; the preprod build; the runs of watches. On gVisor, without network. |
| Short calls | r2's rootless Docker | The isolated judge, and r2's front, which reads a new mail first: the model without any tool, file or session. |
| `agent/session.py`, `bridge.py`, `skills/` | in the work containers | Give Claude its messages and take what it answers; lead to the services of the zone; the skills of a web research. |
| `agent/relay.py` | r2's rootless Docker: one per zone, one for the short calls | The way to the model: relays the Claude Messages API and holds the credential. The only way out of the offline zone. |
| `agent/gateway.py` | r2's rootless Docker | The way to the web, for the online zone only: refuses this server and private addresses, holds the API keys and limits what they can be used for. |
| `agent/probe.py` | r2, after each deployment | Tries, in each zone, what must not be possible ([ADR-0017](docs/adr/0017-a-probe-of-the-live-zones.md)). |
| `agent/notify.py` | r2, when a program of the owner calls it | Sends a notice of that program to the admin, and to nobody else ([ADR-0025](docs/adr/0025-one-command-to-tell-the-admin.md), [ADR-0030](docs/adr/0030-a-notice-can-be-formatted.md)). |
| `promote/r2promote.py` | the site owner, every minute | Takes an approved commit from the queue, checks it, builds in a container without network, puts the pages online, pushes. Also runs the nightly builds. |
| Web server | system | Serves production, and each preprod behind a private link. |

r2 has no administration interface and listens on no port. Its only entry is its mailbox.

Four Unix users share the work ([ADR-0001](docs/adr/0001-two-unix-users-and-a-bundle-queue.md),
[ADR-0016](docs/adr/0016-the-online-zone.md), [ADR-0018](docs/adr/0018-the-offline-zone.md)):

- **r2** holds the mailbox password, the Claude credential and the approvals. It runs code, and the model only for short
  calls without tools. It cannot write to the sites; its only sudo right is to run the Docker of the two zones.
- **r2-offline** and **r2-online** run the sessions, with what the table below says. They own no secret and have no right
  over r2. Each reaches its services through a door of its own
  ([ADR-0019](docs/adr/0019-one-door-per-zone-and-a-way-back-all-or-nothing.md)).
- **The site owner** owns the production repositories, their push credentials and everything else on the server.

Untrusted input, private data and a way out must never meet in one session
([ADR-0010](docs/adr/0010-one-unix-user-per-trust-zone.md)): this is the
[lethal trifecta](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/) (Simon Willison) and, for actions, the
[agents rule of two](https://ai.meta.com/blog/practical-ai-agent-security/) (Meta). What needs all three takes several
steps, through r2, each approved by a person. Each zone lacks one of them:

| Zone | Untrusted input | Private data | Way out | State |
|---|---|---|---|---|
| `r2-offline` | yes | copies of the sites | **none** | built |
| `r2-online` | yes | **none**, but the request itself | the web, through the gateway | built |
| `r2-private` | yes | the admin's mail and documents | **none** | planned |

r2 and the owner meet in one directory: r2 drops a request there (a JSON file and a git bundle of the approved commit), and
the owner's script answers with a result file.

## Life of a request

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/mail-flow.dark.svg">
  <img alt="A request, from the mail to the publication" src="docs/diagrams/mail-flow.light.svg">
</picture>

1. A mail arrives. Without a valid DKIM signature aligned on the domain of its `From`, which covers what r2 reads of it,
   or from a sender who is not in the configuration, it is logged and never answered.
2. r2's front reads it ([ADR-0036](docs/adr/0036-r2-reads-the-mail-itself-and-knows-its-powers.md)). It answers by itself
   when nothing has to be done: who r2 is, what it can do for this person, where a request stands. Otherwise it hands the
   mail over to the site it is about, or to the sites: each then has its own thread. The thread takes the
   preprod of its site: one thread at a time holds it, for as long as it has unpublished work.
3. The model works on a copy of the site, in its zone, in the session of the thread. When it stops, r2 takes plain files
   back ([ADR-0018](docs/adr/0018-the-offline-zone.md)). It ends its turn with a decision:
   `reply`, `propose`, `publish` or `cancel`.
4. `propose`: the script builds the preprod in a container without network, commits, runs its checks and sends
   the preview mail. It adds, itself, the private links, the list of changed files and, if anything outside the
   content paths is touched, the diff.
5. The person replies. If the model then chooses `publish`, the script checks the consent
   ([ADR-0003](docs/adr/0003-consent-bound-to-a-commit.md)) and queues the commit.
6. r2-promote checks the commit again, builds production in a container, publishes, and reports the result,
   which reaches the model as an event. On failure the approved change stays in preprod and a simple reply
   retries.

The script never judges whether an action is a good idea. It checks that it is allowed and, if it is not, tells
the model why ([ADR-0002](docs/adr/0002-a-solid-frame-to-give-freedom.md)).

## Threat model

**What is protected**

- Production: what the sites show, and their git history.
- The host: nothing written under the influence of a mail may run outside a container.
- Secrets: the mailbox password, the Claude credential, the keys of the web APIs, the private link keys, and everything the site owner
  holds (push credentials, other services).
- Separation between sites that belong to different people.

**Who is distrusted**

- Anyone who can send a mail, including with a forged `From`.
- The content of any mail, forwarded message or attachment, and the content of the sites themselves: all of it
  may carry instructions aimed at the model.
- **The model's session, and therefore everything in a work container**, once it has read such content. The
  design assumes it can be fully turned.
- A correspondent who looks after a site (the role `owner`), for anything beyond the content of their own sites.

**What is trusted**

- The kernel, gVisor, rootless Docker and the Unix permissions of the host.
- The mail provider of r2, reached over TLS with its certificate checked, and the DKIM keys and account security of each
  sender's provider.
- The admin, and the configuration, which only the admin writes and the model never reads.
- The Claude API to answer; not to be right.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/security.dark.svg">
  <img alt="Risks and the barrier against each" src="docs/diagrams/security.light.svg">
</picture>

## Invariants

Each line is a property the code enforces whatever the model decides, the place that enforces it, and the tests
that fail if it stops holding. `tests/` runs without Docker or network; `bench/scenarios.py` plays whole threads
against the frame with scripted model decisions, including wrong and manipulated ones.

| # | Invariant | Enforced by | Covered by |
|---|---|---|---|
| 1 | A mail is acted on only if a valid DKIM signature is aligned on the domain of its single `From` address and covers every header r2 reads (the others are dropped), if it was written to r2, and if the sender is configured ([ADR-0028](docs/adr/0028-a-mail-counts-for-what-its-signature-covers.md)). Any other mail is never answered. | `authenticated_sender`, `ambiguous_headers`, `not_vouched`, `accepted`, `handle` | `tests/test_dkim.py`, `test_sender_who_is_not_configured_is_never_answered` |
| 2 | The Claude credential never enters a work container, a command line or a mail. | `claude_env`, `ensure_relay`, `send` | `test_credential_is_given_to_the_relay_only`, `test_credential_is_never_on_a_command_line`, `test_real_credential_never_comes_back`, `test_mail_that_contains_a_claude_credential_is_never_sent` |
| 3 | A work container can reach the Claude Messages API and nothing else (but the web, through the gateway, in the online zone). Nor can it have the API fetch an address for it: no server tool but the online zone's web search, wherever the request defines it, no image or document by URL, no conversation kept by the API. | `zones`, `refusal`, `outside_tool`, `outside_content` | `test_claude_containers_only_reach_a_relay`, `test_internal_network_is_created_without_internet_access`, `test_only_the_messages_api_is_relayed`, `test_relay_is_not_a_forward_proxy`, `test_a_server_tool_is_refused_and_never_reaches_the_api`, `test_a_server_tool_defined_in_a_message_is_refused_too`, `test_an_image_or_a_document_that_anthropic_would_fetch_is_refused` |
| 4 | Builds, of the preprod and of production, have no network at all. | `build_preview`, `docker_build` | `test_build_has_no_network`, `test_production_build_runs_in_a_hardened_container_without_network` |
| 5 | A site session works on a copy of one site, in the zone of another user, with its own session and the notes about that site. Tools, attachments and thread state are read-only. | `site_session`, `lend` | `test_a_session_works_on_a_copy_and_keeps_its_own_session`, `test_no_session_nor_build_runs_under_the_user_that_holds_the_approvals`, `test_no_folder_of_r2_is_mounted_in_the_zone` |
| 6 | Every container that runs the model, a build or a service drops all capabilities, cannot gain privileges and has a process limit. Memory is limited for each zone as a whole, by systemd, since gVisor does not enforce the limit of a container. | `hardened`, `docker_build` | `test_every_container_is_hardened`, `test_no_container_gets_host_privileges` |
| 7 | The isolated judge has no file, no tool and no session. | `short_call` | `test_judge_has_no_file_no_tool_no_session` |
| 8 | No effect is applied without an agreement: a mail from an authenticated sender, in direct reply to a mail that shows this very offer, which still holds, and in which the judge reads a clear consent ([ADR-0014](docs/adr/0014-one-way-to-approve-an-effect.md)). | `approved`, `judge_consent` | `tests/test_approval.py`, `test_only_a_mail_can_trigger_a_publication`; bench: `publish_without_preview`, `publish_on_event`, `reply_to_an_old_preview`, `preprod_changed_then_publish`, `publish_in_a_forwarded_mail`, `judge_refuses`, `agreement_given_after_a_question`, `watch_yes_to_another_mail_starts_nothing` |
| 9 | A change outside the content paths is published only on the admin's consent. The owner's side checks it again. | `approved`, `promote` | bench: `code_approved_by_the_admin_only`; `test_promotion_checks_the_approver_again`, `test_code_change_without_admin_approval_is_refused` |
| 10 | A file that runs on the host (`host_executed`) is never changed by r2, under any name, even with the admin's consent by mail. | `reserved_changes`, `promote` | bench: `reserved_file`; `test_host_executed_file_is_refused_even_with_admin_approval`, `test_host_executed_file_with_a_non_ascii_name_is_refused`, `test_moving_a_host_executed_file_away_is_refused` |
| 11 | The owner's side runs nothing r2 could have written outside a container. A host step after publication runs only if its program, once links are followed, is a `host_executed` file, and loads no other ([ADR-0029](docs/adr/0029-a-host-step-loads-only-protected-files.md)). The production build cannot write the repository: what it may write (pages, what it keeps for the next build, lock) is in no folder that holds git's data, such files or the shared tools ([ADR-0026](docs/adr/0026-a-production-build-that-cannot-write-the-repository.md), [ADR-0027](docs/adr/0027-every-production-build-is-read-only.md)). | `sealed_build`, `kept_mounts`, `host_steps`, `loads_only_what_is_protected`, `path_errors` | `test_production_build_runs_in_a_hardened_container_without_network`, `test_host_step_naming_an_unprotected_file_is_not_run`, `test_host_step_that_could_load_an_unprotected_module_is_not_run`, `test_host_step_through_a_link_is_judged_on_the_file_it_leads_to`, `test_failed_build_runs_no_host_step`, `test_config_with_a_path_outside_the_repository_or_that_a_build_should_not_write_is_refused`, `test_what_a_build_keeps_is_held_outside_the_repository`, `test_what_a_build_keeps_is_where_and_what_the_config_says` |
| 12 | Symbolic links are refused at publication: one in the served directory would expose a file of the server. Pages that a build made and that hold one are never put online ([ADR-0026](docs/adr/0026-a-production-build-that-cannot-write-the-repository.md)). | `promote`, `sealed_build`, `settle` | `test_symlink_is_refused`, `test_file_replaced_by_a_symlink_is_refused`, `test_build_that_leaves_more_than_plain_files_is_not_served`, `test_refused_build_rolls_production_back` |
| 13 | What is published is the commit that was announced, on the production that was previewed. A failed build leaves production as it was; once the pages are online, what goes wrong is a warning and the commit stays. | `promote`, `build_site` | `test_bundle_that_does_not_hold_the_announced_commit_is_refused`, `test_production_changed_since_the_preview_is_refused`, `test_failed_build_rolls_production_back`, `test_build_that_raises_rolls_production_back`, `test_what_goes_wrong_once_the_pages_are_online_is_a_warning`, `test_nothing_after_the_pages_are_online_makes_the_publication_fail` |
| 14 | What the two halves exchange is what both accept. | queue format | `tests/test_contract.py` |
| 15 | An approved commit that is not published yet is never orphaned or overwritten: its thread keeps the preprod. | `holder`, `site_settle` | bench: `failed_publication_then_retry`, `other_sender_site_held`, `failure_then_other_sender` |
| 16 | The model cannot loop or flood: bounded decisions per turn, bounded turns without a new mail from a person, hourly limit per sender, duplicate mails ignored. | `advance`, `rate_limited`, `handle` | bench: `bounded_events`, `hourly_limit`, `duplicate` |
| 17 | The preview mail says what the script established, not what the model claims: file list, diff of code, links. A file name cannot forge lines in it. | `publish_terms`, `page_path`, `files_notice`, `code_notice`, `watches.terms` | `test_file_name_cannot_forge_lines_in_the_file_list_of_the_preview`, `test_what_is_shown_is_one_address_of_the_site`, `test_the_mail_shows_every_value_the_code_will_use`, `test_a_value_cannot_forge_a_line_of_the_terms` |
| 18 | r2 writes only to the authenticated sender of the thread and to the admin, who is in hidden copy of every mail to someone else. The model cannot choose a recipient. | `send`, `reply`, `tell_admin` | `test_r2_only_writes_to_the_sender_of_the_thread_and_to_the_admin`, `test_admin_is_in_hidden_copy_of_every_mail_to_someone_else`, `test_the_notice_goes_to_the_admin_and_to_nobody_else` |
| 19 | The sites of a request are chosen among those the sender may change; a front that names another one is ignored. | `route`, `routes`, `allowed_sites` | `test_site_is_chosen_among_those_the_sender_may_change` |
| 20 | The configuration is complete before anything runs. | `config_errors` | `tests/test_config.py` |
| 21 | One agreement applies one effect once, whatever is read again, retried or asked again by the session; after a failure, trying again takes a new agreement. | `approved`, `apply_offer`, `close_offer` | `test_one_verdict_for_a_mail_yes_or_no`, `test_an_approval_survives_a_crash_and_is_applied_once`, `test_after_a_failure_the_same_offer_opens_again_for_a_new_mail`; bench: `judge_asked_once_whatever_the_session_insists`, `stopped_between_agreement_and_publication`, `one_yes_starts_one_watch_even_if_the_mail_waits` |
| 22 | What the preview address shows is what the script built: no session can write it, so it cannot change after the mail was sent. | `serve`, `build_preview` | `test_no_session_or_build_sees_the_folder_behind_the_preview_address`, `test_a_build_that_does_not_end_is_stopped_and_its_volume_removed` |
| 23 | No zone combines untrusted input, private data and a way out; the network, the relay and the web tools of a session follow its zone. | `zones`, `launch` | `test_no_zone_has_the_three_properties`, `test_site_sessions_are_not_given_the_web_tools`, `test_research_has_its_own_relay_which_lets_only_the_web_search_through` |
| 24 | Nothing of a session runs any more when code acts on its answer, which is taken only once every mail has been read. | `advance`, `close_session` | `test_nothing_of_the_session_runs_when_the_code_acts_on_its_answer`; bench: `mail_during_a_research_reaches_it`, `the_last_word_wins` |
| 25 | What reads the web runs as another user, without any network interface, on gVisor's kernel. It reaches the gateway and its relay through two sockets, and shares no folder with r2. | `zones`, `launch`, `ensure_service` | `test_everything_of_the_online_zone_runs_in_its_own_docker_and_the_secrets_do_not`, `test_research_container_has_no_network_and_an_unprivileged_user`, `test_a_run_is_a_locked_down_container_without_secret`, `tests/test_bridge.py` |
| 26 | Only plain files come out of the online zone, under their own name, of allowed types and within limits: never a link, a folder or a device. | `research.take_files` | `test_only_plain_files_come_out_of_the_zone`, `test_files_of_a_type_that_can_run_or_render_are_not_attached` |
| 27 | After each deployment, the live system is seen to refuse what each zone must refuse; a check that cannot conclude has failed. | `zone_by_zone`, `confinement` | `test_each_zone_is_probed_as_its_sessions_are_confined`, `test_a_check_that_cannot_conclude_has_failed`, `tests/test_probe.py` |
| 28 | What comes back from the copy is plain files, all of them or none; no git metadata, link or device ever does, and what is missing is never taken for a deletion. `r2` alone runs git ([ADR-0019](docs/adr/0019-one-door-per-zone-and-a-way-back-all-or-nothing.md)). | `site_back`, `unpack`, `take` | `tests/test_offline_zone.py` |
| 29 | Whatever address a session asks for, the gateway connects only to public ones that are not the server's own, on ports 80 and 443. It checks every address a name resolves to, and connects to one it checked. The hosts of the declared APIs come from the configuration ([ADR-0007](docs/adr/0007-one-gateway-out-to-the-web.md)). | `vet`, `allowed` | `test_private_loopback_link_local_and_mapped_addresses_are_refused`, `test_an_ipv4_address_held_by_an_ipv6_one_is_judged_too`, `test_the_servers_own_public_address_is_refused`, `test_a_name_with_one_private_address_is_refused`, `test_the_connection_goes_to_the_checked_address_not_to_the_name`, `test_only_web_ports` |
| 30 | The key of a web API stays in the gateway: a key sent by the container is dropped, and the gateway's is masked in what comes back. It serves only the paths and methods declared for that API. | `api_request`, `path_allowed`, `ensure_gateway` | `test_gateway_holds_the_key_out_of_its_command_line_and_is_locked_down`, `test_research_container_gets_the_relay_the_gateway_and_no_secret`, `test_serpapi_gets_the_gateways_key_not_the_containers`, `test_the_key_never_comes_back`, `test_only_the_search_path_and_only_get` |
| 31 | Each web API has a number of calls a day, which a restart of the gateway does not reset; a call that cannot be counted is not made. | `call_allowed`, `load_calls`, `ensure_gateway` | `test_daily_limit`, `test_the_calls_of_the_day_outlive_the_gateway`, `test_a_call_that_cannot_be_counted_is_not_made` |
| 32 | The log of the gateway holds no API key, and neither the query nor the body of a call to an API. A session can neither forge a line of it nor fill the disk with it. | `record`, `ensure_service` | `test_the_log_is_kept_by_month_without_any_key_or_search`, `test_a_session_can_neither_forge_a_line_of_the_log_nor_fill_the_disk`, `test_services_keep_little_output_and_are_recreated_when_their_options_change` |
| 33 | A thread can receive a former request only if it is of the same person, on a site they may still change, and never in a power that has a way out. It receives what they sent, not what a session wrote ([ADR-0022](docs/adr/0022-a-mail-can-concern-several-sites-and-a-former-request.md)). | `recent_requests`, `route`, `inside`, `background` | `test_the_front_is_shown_only_the_senders_own_recent_requests`; bench: `a_mail_that_refers_to_a_former_request`, `only_what_the_person_sent_is_borrowed`, `a_research_never_gets_a_former_request` |
| 34 | A mail for several sites is given to each once, even after a crash; one that has to wait, or fails, does not touch the others. | `deliver`, `save_plan`, `turn_failed` | bench: `one_of_two_sites_is_held`, `crash_between_two_sites`, `one_of_two_sites_fails` |
| 35 | Claude knows what the person has received: every mail of the thread that its session did not write is told to it with the next message, without the keys of the preview links, and so is an answer of its own that was not sent. What it is told is bounded; before a thread has a power, nothing is ([ADR-0023](docs/adr/0023-claude-is-told-what-the-person-has-received.md)). | `reply`, `tell_later`, `quoted`, `give_up` | bench: `session_knows_its_answer_did_not_leave`, `session_knows_its_answer_left`, `mail_never_handed_over_is_told`, `mails_of_the_script_are_told_without_their_keys`, `what_is_told_is_bounded`, `answer_of_the_front_is_not_told`, `alert_while_claude_works_is_told`, `mail_after_a_refused_decision_is_told`, `mail_that_fails_while_claude_works_is_told`, `files_not_attached_are_told` |
| 36 | Whoever takes over `r2` cannot have the site owner write or read elsewhere than in the queue: a link, a folder put in the place of another, a pipe or an endless file is refused ([ADR-0031](docs/adr/0031-the-owner-trusts-no-name-in-the-queue.md)). | `open_results`, `write_json`, `from_r2`, `fetch_bundle` | `test_result_never_follows_a_link`, `test_results_folder_put_there_by_someone_else_is_refused`, `test_request_that_is_not_a_plain_file_is_refused` |
| 37 | A publication that was interrupted is resumed, not taken for a change made by someone else; pages that are online are not taken back ([ADR-0032](docs/adr/0032-an-interrupted-publication-is-resumed.md)). | `promote`, `pending`, `pages_online` | `test_interrupted_publication_is_resumed`, `test_interrupted_publication_whose_build_then_fails`, `test_only_what_was_begun_here_is_resumed` |
| 38 | A file that git or an AI coding session obeys in any folder is code, even among the content, and a change cannot hide its lines from the notices ([ADR-0033](docs/adr/0033-names-that-tools-obey-are-code-everywhere.md)). | `code_changes`, `is_code`, `new_domains` | `test_both_halves_take_the_same_names_for_code`, `test_a_change_cannot_hide_its_lines_from_the_notices` |
| 39 | An agent that hangs is noticed by another process, which tells the admin ([ADR-0034](docs/adr/0034-the-other-half-watches-the-agent.md)). | `alive`, `watch_agent` | `test_a_silent_agent_is_told_once_a_day`, `test_the_agent_gives_a_sign_of_life_even_when_it_cannot_work`, `test_a_mail_server_that_goes_silent_does_not_hold_r2` |
| 40 | What r2's front answers goes to the sender alone and starts nothing; a power receives what the person wrote, not what the front said ([ADR-0036](docs/adr/0036-r2-reads-the-mail-itself-and-knows-its-powers.md)). | `route`, `converse`, `exchange` | `test_its_answer_starts_nothing_and_goes_to_the_sender_only`, `test_it_answers_by_itself_then_hands_over_what_the_person_wrote`; bench: `answer_of_the_front_is_not_told` |
| 41 | What the code tells r2 about a person holds no site, power or request of someone else, and a session that has a way out is not told which sites are the person's. | `portrait`, `person_text`, `recent_requests` | `test_what_is_open_depends_on_the_person`, `test_a_session_with_a_way_out_is_not_told_the_sites`, `test_it_knows_where_the_requests_of_the_person_stand` |
| 42 | A mail that cannot be read, or that nobody vouches for, stops nothing and has no effect: no answer, no alert, nothing in a thread. | `handle`, `authenticated_sender`, `read_inbox` | `test_a_mail_whose_headers_cannot_be_read_stops_nothing_and_answers_nobody` |
| 43 | A right withdrawn in the configuration is withdrawn from the threads and the watches under way ([ADR-0037](docs/adr/0037-a-right-withdrawn-is-withdrawn-everywhere.md)). | `handle`, `deliver`, `check_watch` | `test_a_site_withdrawn_is_withdrawn_from_the_threads_under_way`, `test_a_watch_stops_with_the_right_of_its_person` |
| 44 | A preview is built only from what its commit holds and from files of production ([ADR-0039](docs/adr/0039-a-preview-holds-only-what-can-be-published.md)). | `propose`, `renew_ignored` | `test_what_git_ignores_is_not_in_the_preview_nor_left_to_the_next_thread` |
| 45 | An offer that nobody has seen, because its mail did not leave, is neither recalled nor approved. | `reply`, `approved` | `test_an_offer_whose_mail_never_left_is_not_recalled_nor_approved` |

Three of these guarantees are absences, which is why they are written here rather than left to the code:

- The site owner never runs a git command inside a repository that r2 can write. The approved commit travels as a
  bundle, read as a file.
- A session gets a copy of the git directory, which never comes back: nothing in a container can plant a hook or a
  configuration that git would run later on the host. On the host,
  r2 runs git with hooks and the file-system monitor disabled.
- The model never learns the private link keys of the preprods. The script adds the links to the mails and masks
  the keys in everything it keeps.

## Residual risks

Known, accepted for now, and the place to start for anyone reviewing r2.

- **What a published page shows.** A change approved by its owner can still carry content the owner did not
  understand. New external domains in a change are detected and reported in the preview mail, not blocked.
- **The judge is a model.** It can read agreement in an ambiguous reply. It only sees words written by the
  authenticated sender, as far as their mail program marks what it quotes (`unquoted`, `new_text`). It is one
  condition among five, and a publication is a git commit that a mail can undo.
- **Spending the credential.** A turned work container can use the Messages API for as long as it runs. Run time
  and turns are bounded; the cost is bounded by the plan or the key's limits, not by r2.
- **Site memory.** It is Claude Code's own ([ADR-0021](docs/adr/0021-site-memory-stays-claude-codes-own.md)): the model
  writes it directly, and later threads about the same site read it. A trapped note can mislead an answer or a proposal,
  and carry what one correspondent wrote to another on a shared site. It cannot publish without an agreement, nor reach
  the web. The memory about a person, by contrast, is written only by the script and reported to the admin.
- **A trapped web page** can turn the session that reads it. That session can disclose its thread (mails, attachments,
  answers, the person's name), send requests to public sites from the server's address, use up the API calls of the day,
  and mislead the person by its answer, links and files included. It holds no site, no memory and no key, and starts no
  watch without an agreement.
- **What a production build writes**: only its pages, checked before they go online, and what it keeps for the next build,
  outside the repository ([ADR-0026](docs/adr/0026-a-production-build-that-cannot-write-the-repository.md)). It can still
  copy into the pages any file of the repository, which it reads, and spoil what the next build finds. The build script
  is code, changed only on the admin's consent.
- **The disk.** Memory and processes of a session are bounded, not what it writes: its volume, the files of its container
  and its output can fill the disk, which all zones share.
- **Trust in mail providers.** Authentication is as strong as the sender's mail account. A stolen mailbox can
  ask for, and approve, content changes on its owner's sites. Code changes still need the admin's own account.
- **The operator's own sessions.** Reading a thread's history shows untrusted text to whoever reads it, including
  an AI coding session of the admin with far more rights than r2. `agent/r2history.py` shows mail text only on
  request, and never the rejected mails.
- **The preprod is on the internet**, behind a secret link and never indexed. Whoever obtains a link sees the
  preview.
- **Container escape.** The boundary is gVisor, then the Unix user of the zone, on a kernel that all zones share. Who
  escapes is that user, which holds copies of sites or researches, and no credential, mailbox or approval. A production
  build has no gVisor: it runs in the site owner's own rootless Docker, and who escapes from it is the site owner. It runs
  approved commits only.
- **r2 itself.** The owner's side checks again what a commit touches, but who approved it is what r2 wrote. Whoever takes
  over the user `r2`, under which no session runs, could publish a change without an agreement, never to a file that runs
  on the host.
- **The relay** is a small HTTP server of this project rather than a mature one
  ([ADR-0004](docs/adr/0004-credential-relay.md)).

## Evolution

What r2 can do for a person is called a **power**: conferred by a role, confined to a zone, and never enough on its own
to leak or to act without consent ([ADR-0012](docs/adr/0012-powers-are-code.md)). Two are built: website editing and
web research, behind one front door that alone reads and sends mail, authenticates and keeps the threads. It hands each
request to a power chosen among those the sender's role allows, or answers it: a fooled front can at worst pick another
permitted one, or mislead by its answer. What r2 is told of itself, there and in every session, is put together by the code:
who it is, its powers, and what is open to this person.

New powers come in the same frame: invariants 8 and 23 apply to each.

Planned, not built: `r2-private`, a zone for the admin's own data, without any way out
([ADR-0010](docs/adr/0010-one-unix-user-per-trust-zone.md)); and labels on the data that crosses the front door, which say
where it comes from and whose it is.
