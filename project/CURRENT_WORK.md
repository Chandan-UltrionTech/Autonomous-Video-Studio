# Current work

2026-12-11. The provided folder started as a specification pack without source code, prior media, test suite, or .git. Runtime audit found Windows, 12 logical CPUs, 15.4 GiB RAM and about 2.4 GiB free on E:. Docker CLI is installed and the Linux daemon pipe is unavailable. PostgreSQL 18 responds on localhost; an authenticated application database has not been provisioned. Credential discovery checked names only. See the runtime contract in contracts/IMPLEMENTATION_V1.md.

Owners: integration, API, research, and publication at root; provider adapters in backend/studio/providers; safe render templates in backend/studio/media; browser in web. Changes are directory-isolated inside the shared folder. Next: durable storage and transitions, authorization, source discovery, workflow integration, then executable verification.
