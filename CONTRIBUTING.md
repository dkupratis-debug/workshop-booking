# Contributing

Open an issue describing the problem, the expected behavior, and a small fictional example. Keep real names, customer data, credentials and database files out of reports.

Use a branch and pull request. Run the checks in README.md before proposing a change. Preserve the local-only boundary and do not change the demo actors into real accounts without a separate design for authentication and deployment.

Frontend edits belong in `frontend/*.ts`. Run `npm run build` and commit the generated `src/workshop_booking/static/*.js` files with the TypeScript source. Runtime users can then run the Python app without installing Node.

For reservation changes, cover both normal behavior and competing requests. A single sequential happy-path test is not evidence of concurrency safety. Keep tests deterministic by injecting the clock and using a temporary database.

For UI changes, check keyboard operation, error handling, phone widths and reduced motion. Do not invent successful HTTP results for the race demonstration; display the actual results.
