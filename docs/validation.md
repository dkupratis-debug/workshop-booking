# Validation record

Local checks on December 20, 2026. The CI badges in the README link to hosted results; a local result does not establish that another operating system or hosted scan passed.

## Automated

- **97 Python tests** passed on Windows with Python 3.13.17 and Flask 3.1.3.
- **13 frontend tests** passed on Node 22.24.0 and Node 26.8.2. Repeating the tests across runtimes does not make them 26 distinct tests.
- TypeScript 5.9.3 strict compilation, Ruff lint/format, and actionlint passed. Optional actionlint shellcheck/pyflakes integrations were unavailable locally.
- The built Python wheel was installed into a temporary folder outside the source tree. A subprocess verified it imported that installed copy and served its HTML, JavaScript modules, stylesheet and database health response.
- npm reported no known vulnerabilities in the checked frontend dependency tree. This is not a full application or Python dependency audit.

The backend cases include simultaneous HTTP requests to a real threaded local server, independent database connections, a direct SQL uniqueness violation, same-key races, cancellation and expiry replay, busy-transaction rollback, actor checks, invalid input and bounded body parsing. They do not establish a production throughput number.

## Browser

The working local app was exercised with actual HTTP requests:

- New reservation returned 201; explicit retry returned 200 with the same ID.
- Cancellation returned the cancelled record. Replaying the original booking after cancellation returned that same cancelled ID without reserving the slot again.
- Competing Avery/Jordan requests returned 201 and 409. Reloading retained exactly the winning booking.
- Enter reserved a slot and Space cancelled it. Focus returned to the corresponding visible action.
- Changing the selected actor did not change the actor/key of a previous request's explicit retry. UTC display changed the labels without changing slot identity.

Responsive review used a static capture of the app's rendered DOM and actual stylesheet in narrow Browser frames; its controls were inactive. It is a layout check, not evidence of a native mobile browser session. Operating-system accessibility settings, screen readers, Safari and Firefox were not exercised.

The final capture had no horizontal document overflow at 320, 360 or 768 pixels, including 360 pixels with computed text sizes doubled. Header and schedule-summary wrapping were corrected after the enlarged-text check exposed overflow.

## Findings corrected before publication

- A successful repeated cancellation no longer claims that the time is available: another actor may already have booked it.
- The generated-asset CI guard checks untracked as well as modified output, preventing a build from hiding a forgotten JavaScript file.
- Bounded server-terminated request streams are checked for a one-byte overflow after a valid JSON prefix.
- Small reserved-state labels and activity numbers were darkened for text contrast.
- The installed-wheel check resolves both paths before comparing them, accommodating Windows temporary-directory aliases.

Security scope remains in [SECURITY.md](../SECURITY.md). Fictional actor selection is not authentication, and no public application deployment is claimed.
