# Autonomous Video Studio | Sandbox and production readiness

**21 December 2026 · Local verification complete · Live pilot pending**

AVS has passed local engineering checks. **Production release remains on hold.** The local sandbox can render and replay real video projects. We have yet to demonstrate that a paid cloud coding agent can create a suitable original project, that AVS can improve it autonomously, and that the hosted system can deliver it safely while the user is offline.

The proposed pilot budget is **$50 in API funding** for a controlled pilot, with a **$10 first-job target** and one job at a time. Require a cost and quality report before expanding. The pilot excludes public posting, a hosting purchase or the full campaign.

## 1. What is actually finished?

| Area | Evidence available today | What remains unproven |
|---|---|---|
| Local sandbox | Docker and gVisor isolation, malicious workload tests, resource controls and renderer socket recovery passed locally. | Security and reliability on the intended production host. |
| Video rendering | Manim and Remotion rendered real MP4s. Repairs changed one scene and reused the other. Both saved projects replayed successfully. | Whether cloud agents consistently produce original, compatible projects and follow the scene contract. Older single-entry projects rerender in full. |
| Autonomous workflow | Local tests exercised manual requests, blank Autopilot, critique, repair, version selection and review. | Live research, authorship, audiovisual judgment and repair. Tests used scripted provider responses. |
| Recovery and costs | Worker termination, upload recovery, budget enforcement, PostgreSQL restore and S3-compatible storage passed local tests. | Real provider file deletion, delayed charges, duplicate billing prevention and recovery across hosted outages. |
| Publishing | Tests exercised exact-version approval, rejection of altered content and interrupted uploads. | An authorized upload to a real test account, processing confirmation and a verified post ID or URL. |

**Quality caveat.** The local video samples prove rendering mechanics. The motion detector classified all eight seconds of both simple Manim samples as nearly static. These samples should not be presented as evidence of customer-ready creative quality.

## 2. What coding and engineering work is left?

The local sandbox passed the scenarios tested. Both crash safeguards in Section 6 are implemented and locally verified. The sandbox still needs verification on the intended host. The rest of this table covers the wider product.

| Work | Status | Owner and completion condition |
|---|---|---|
| Prepare a release candidate | Required before deployment | Engineering reviews the uncommitted workspace changes, freezes an exact revision, builds pinned images and runs the full regression suite against that revision. |
| Activate cloud providers | Configuration and live integration required | Engineering validates model access, session creation, restricted environments, source downloads, usage reporting and file cleanup. Fix adapter or permission mismatches found during testing. |
| Deploy the hosted sandbox and application | Required infrastructure work | Platform engineering provisions Linux workers, private rendering services, PostgreSQL, object storage, HTTPS, secrets, monitoring and backups. Apply migration `0021_upload_cleanup`. Prove restore, isolation, cancellation and operation after the browser disconnects. |
| Validate autonomous repair | Possible additional coding | Engineering and creative leads inspect a deliberately weak first cut, its critique and the revised cut. Verify that the intended scene changed and the stronger version survived. Broad restructuring currently goes through coding-agent instructions. Effective screenplay rewriting is unproven. |
| Calibrate quality and cost controls | Evidence-dependent work | Review measured costs and repair decisions. Adjust limits or repair logic if needed. Current confidence thresholds have not been calibrated against independent human ratings. |
| Connect publishing | Account setup and live verification required | Engineering and an authorized reviewer verify OAuth access, approve one exact version and destination, then confirm the platform receipt. Resolve any platform-specific failures. |

No sandbox rewrite is currently planned. The main uncertainty is how much remediation the live runs will require. Any repeatable failure should become a tracked engineering issue with a regression test before release.

## 3. Proposed approval sequence

### A. First live pilot

- Enable a billing-backed OpenAI project with Agents API access, a Gemini project for independent video and audio review, and Claude Managed Agents access with an agent ID and restricted cloud environment ID. Confirm account eligibility before purchasing credits. Store secrets in the approved secret store.
- Start with one short production, one repair cycle and automatic publishing disabled. Use OpenAI for primary authorship and Gemini for review. Verify Claude separately as the second coding provider.
- Return the original request, cloud session evidence, executable project, rendered video, critique, repair comparison, cleanup receipts and measured charges.
- **Stop and report** if required access is missing, the project cannot render safely, charges cannot be reconciled, or the next job exceeds the approved allowance. Provider metering can lag.

### B. Complete live acceptance after reviewing pilot results

Cover mathematical Manim, cinematic Remotion, original 3D animation, character storytelling, blank Autopilot, timestamped revision, a deliberately deficient cut and worker interruption. Include portrait and landscape output, concurrent jobs, cancellation and budget exhaustion.

Run the registered creative benchmark separately. It requires **30 videos across five categories, 15 blinded pairs and at least 45 independent judgments**. Recruit three independent reviewers. Promotion requires at least 70% preference among non-tied pairs, a median score of at least 4/5, no category median regression and no critical integrity or rights failures. No human results are recorded yet.

### C. Hosted release checks

Validate the deployed environment and confirm licensing, media rights and account permissions. Authorize a specific test channel separately. Require an actual verified publication receipt and a final sign-off against all 18 product criteria and 14 launch gates before public release.

## 4. Funding and schedule

These are planning allowances in USD. No paid production was run during the offline audit. Actual provider usage and throughput remain unknown.

| Funding request | OpenAI | Anthropic | Gemini | Total |
|---|---:|---:|---:|---:|
| Pilot only | $25 | $15 | $10 | **$50** |
| Proposed full API allocation, including pilot | $220 | $50 | $30 | **$300** |

Provider minimum purchases may differ. Return for approval if a minimum exceeds the pilot allocation. Allow approximately **$150 for the first month of hosting**, subject to a deployment quote. The combined planning allowance is **$450**, including the pilot. It excludes staff time, paid reviewers, taxes and any required commercial licenses. Optional third-party media services are outside this estimate.

**Engineering effort is estimated at 50–96 hours, approximately 7–12 working days** with prompt access and reviewer availability. Allow **2–4 calendar weeks** if approvals or scheduling take longer. This estimate covers activation, testing, deployment and reporting. Major compatibility fixes or another creative benchmark round could increase both time and cost.

## 5. Next steps

- [ ] Approve the $50 pilot only, subject to provider access and billing minimums.
- [ ] Assign an engineering owner and an account administrator for the three AI providers.
- [ ] Nominate a hosting owner and three independent reviewers. Defer hosting purchases until a quote is reviewed.
- [ ] Keep the remaining API budget, hosted rollout and any real publication subject to separate approval.
- [ ] Alternatively, defer the pilot and keep spending disabled.

## Evidence and limitations

The offline audit matched **407 Python tests** to passing results across multiple environments. The original long run had 384 passes, 18 skips and one browser export failure. Supplemental runs covered the skips, the corrected export and four subsequently added tests. A final focused repeat passed 47 tests. The web build, 24 unit tests and 22 browser tests passed. These results do not constitute a single clean run of a frozen release.

Related documents include the [full acceptance matrix](FINAL_OFFLINE_AUDIT.md), [verification history](VERIFICATION.md), [creative benchmark protocol](../quality/CREATIVE_BENCHMARK.md) and [deployment runbook](../operations/RUNBOOK.md). The engineering evidence package is stored locally at `.studio-data/final-audit/verification.zip`.

## 6. Sandbox safeguards implemented · live verification remaining

**Both requested safeguards are implemented for Manim and Remotion. No known coding task remains for these two safeguards.** The tests used real local Linux containers under gVisor, scripted scene sources and no paid provider calls.

| Safeguard | What AVS now does | Local evidence |
|---|---|---|
| Independent deadline | A trusted timer starts inside each container before the scene code. It terminates a stalled render even if the supervising process exits. Docker removes the stopped container. | For each engine, the supervisor exited abruptly during a deliberately slow render. The container remained visible immediately after the crash and disappeared without any recovery call or supervisor restart. With a 12-second limit, Docker reported exits after 12.09–12.21 seconds across four trials, including shutdown overhead. |
| Safe restart cleanup | Every render attempt gets a private host record, an operating-system lock and a matching container label. After a crash the lock is released. Recovery checks the exact name and label and removes only the matching container by full ID. | Both engines passed concurrent recovery. An unrelated render finished, the abandoned attempt produced no accepted file, and one retry produced a fully decodable video. Repeated cleanup was safe. Separate Linux checks protected live locks and mismatched labels. |

The timer is a backstop when no supervisor returns. Restart cleanup can release resources earlier. These safeguards apply to the AVS motion containers. Provider file deletion and cloud billing reconciliation have separate controls.

### Live verification checklist

- [ ] Confirm the deployed image IDs, timer executable, private lease directory and gVisor runtime on the intended host.
- [ ] Repeat the crash and concurrent recovery tests below on an isolated staging worker. Check that no abandoned container or duplicate accepted version remains.
- [ ] With spending approved, render one cloud-authored project per engine. Disconnect the browser, verify the output and reconcile the remote session, upload cleanup and billing.

On a dedicated staging host, use the backend test environment with development dependencies installed and the private Docker engine selected. Export the reviewed image IDs and license determination from Section 7. Keep production credentials out of this shell.

```bash
STUDIO_NO_SPEND=1 AVS_TEST_MOTION_GUARD=1 python -m pytest -v -ra tests/test_motion_guard.py
```

Confirm both deadline cases and both concurrent restart cases explicitly pass. A skipped case is not verification. See [render execution](../backend/studio/media/motion.py), [ownership checks](../backend/studio/media/motion_guard.py) and [tests](../tests/test_motion_guard.py). The wider product still requires the live checks in Sections 2–5.

## 7. Hosting AVS and connecting the sandbox

**Recommended pilot host — one dedicated AWS EC2 Linux VM.** Start with Ubuntu 24.04 LTS on x86-64, 8 vCPUs, 32 GiB RAM and 150 GB of encrypted disk. An [EC2 m7i.2xlarge](https://docs.aws.amazon.com/ec2/latest/instancetypes/gp.html) fits the CPU and memory target. This is a starting size for one production at a time. Check regional pricing before provisioning. The earlier hosting allowance is not a quote for this instance.

Run the AVS application stack and production worker on this VM. Use a **separate, private Docker engine** for the motion broker and its isolated render containers. The supplied Compose overlay shares a Unix socket between the worker and broker. They must share the same Linux host for this setup. There is no remote sandbox URL to enter in AVS. A separate renderer VM would need a different connection design.

```text
Your browser → AVS web → API → database → production worker
                                            ├─ standard renderer
                                            └─ private Unix socket → motion broker → gVisor → Manim or Remotion
```

### 7.1 Prepare the host once

1. Provision the VM with a persistent disk. Restrict SSH to your administrator's IP or private network. Keep the database, Docker, broker, API and port 5173 off the public internet. Use an SSH tunnel for the pilot.
2. Install [Docker Engine and the Compose plugin](https://docs.docker.com/engine/install/ubuntu/). Confirm that the host permits the user namespaces required by the standard renderer. Keep the supplied security profile enabled.
3. Put a reviewed, complete AVS release at `/opt/avs`. Include the latest source, migrations, contracts, web files and infrastructure files. A checkout of an older commit can omit uncommitted changes. Do not copy a developer's credentials, database or local test media.
4. From the release directory, prepare a **new** server configuration. On an existing deployment, retain the database password and encryption key.

```bash
cd /opt/avs
umask 077
test -e .env || cp .env.example .env
chmod 600 .env
nano .env
```

Set these values in `.env`. Replace both placeholders before starting. Generate the database password with `openssl rand -hex 32` and a Fernet-compatible key with `openssl rand -base64 32 | tr '+/' '-_'`. Save them in a password manager and keep them out of Git.

```dotenv
STUDIO_DB_PASSWORD=<unique-64-character-hex-password>
STUDIO_ENCRYPTION_KEY=<unique-Fernet-key>
PUBLIC_BASE_URL=http://127.0.0.1:5173
STUDIO_LOCAL_HTTP=1
STUDIO_WEB_PORT=5173
STUDIO_NO_SPEND=1
```

### 7.2 Start the base AVS stack in four commands

Run these from `/opt/avs` in one Bash terminal on the VM. Replace the example email. The third command is only for a new workspace.

```bash
docker compose config --quiet
docker compose up --build -d --wait db migrate api renderer worker web
docker compose exec api python -m studio bootstrap --name Studio --email admin@example.com
docker compose ps --all
```

Compose runs migrations automatically. Expect the migration process to exit successfully and the long-running services to stay up. Save the workspace slug and administrator password. The publisher is intentionally omitted. **This starts base AVS. Manim and Remotion require the next setup step.**

### 7.3 Connect Manim and Remotion once

A Linux administrator must first provision an isolated Docker daemon, register [gVisor runsc](https://gvisor.dev/docs/user_guide/install/) on that daemon and configure a dedicated `avs-motion` service account. Follow the [private motion worker runbook](../operations/RUNBOOK.md#optional-private-motion-worker). The example below assumes the private engine socket is `/run/avs-engine/docker.sock`. Substitute its actual path. Never mount either Docker socket in the AVS application containers.

**Build the sandbox images.** Run these as the authorized image builder in a separate shell from the application commands. Use only the reviewed build contexts. The development image must be built before Remotion.

```bash
cd /opt/avs
export DOCKER_HOST=unix:///run/avs-engine/docker.sock
docker info --format '{{json .Runtimes}}' | grep -q '"runsc"' || exit 1
docker build -t avs-development:cp2 infra/development
docker build -t avs-manim:pilot infra/manim
docker build -t avs-remotion:pilot infra/remotion
docker image inspect --format '{{.Id}}' avs-manim:pilot avs-remotion:pilot
```

Record the two complete image IDs in order. Close the builder shell. In the application `.env`, add the following values. Replace the placeholders. Confirm [Remotion licensing](https://www.remotion.dev/pricing) before enabling Remotion.

```dotenv
AVS_MOTION_SOCKET_DIRECTORY=/run/avs-motion
STUDIO_MANIM_IMAGE=sha256:<first-image-digest>
STUDIO_REMOTION_IMAGE=sha256:<second-image-digest>
STUDIO_REMOTION_LICENSE_DETERMINATION=<free_tier_eligible-or-company_license>
```

**Start the broker.** Install the same backend release in a dedicated Python 3.12 virtual environment at `/opt/avs-broker/venv`. Use a clean release copy without the application `.env`. Give the broker account access only to the private render engine. Configure the host service manager to create `/run/avs-motion` on every boot with owner `avs-motion`, group ID `10001` and mode `2750`.

On the VM, install Python 3.12, FFmpeg (including ffprobe), the Docker CLI and uv. The following example assumes the administrator has created the dedicated service account, provisioned private engine access and placed a clean copy of the same release at `/opt/avs-broker/source`. Run the installation as a deployment user with write access to the broker installation directory. The service account only needs read and execute access to the installed code.

```bash
cd /opt/avs-broker/source
UV_PROJECT_ENVIRONMENT=/opt/avs-broker/venv uv sync --python 3.12 --frozen --no-dev --no-editable
sudo install -d -m 0750 /etc/avs
echo 'd /run/avs-motion 2750 avs-motion 10001 -' | sudo tee /etc/tmpfiles.d/avs-motion.conf
sudo systemd-tmpfiles --create /etc/tmpfiles.d/avs-motion.conf
```

Create a separate broker environment file at `/etc/avs/motion.env`. Include the same three `STUDIO_*` values from the image block above and the following settings. Do not copy application credentials into this file.

```dotenv
DOCKER_HOST=unix:///run/avs-engine/docker.sock
STUDIO_MOTION_SOCKET=/run/avs-motion/render.sock
STUDIO_MOTION_LEASE_DIR=/var/lib/avs-motion
STUDIO_NO_SPEND=1
```

For persistent operation, save this example as `/etc/systemd/system/avs-motion.service`. The service name and private daemon path are deployment choices. Ensure the private daemon starts at boot and is ready before starting the broker.

```ini
[Unit]
Description=AVS private motion renderer
After=network.target

[Service]
User=avs-motion
Group=10001
StateDirectory=avs-motion
StateDirectoryMode=0700
WorkingDirectory=/opt/avs-broker
EnvironmentFile=/etc/avs/motion.env
ExecStart=/opt/avs-broker/venv/bin/python -m studio.media.motion_service
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Keep the lease directory on persistent local disk, private to the broker account. Use the same directory after a restart and a different directory for each Docker engine. Never mount it in the sandbox. Both pinned images must include GNU `/usr/bin/timeout`. If the private daemon requires a separate socket group, grant it to the broker service account only. Run the following in the **application shell** from `/opt/avs`. After the second command, wait until `sudo test -S /run/avs-motion/render.sock` succeeds before continuing. If it does not, check the service logs below.

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now avs-motion
docker compose -f compose.yaml -f infra/compose.motion.yaml up -d --wait worker
docker compose -f compose.yaml -f infra/compose.motion.yaml exec worker python -c 'from studio.runtime_adapters import available_runtimes; r=available_runtimes(); names=("manim","remotion"); print({n:(r[n].available,r[n].detail) for n in names}); raise SystemExit(0 if all(r[n].available for n in names) else 1)'
```

Both engines should report `True`. If either fails, inspect `sudo journalctl -u avs-motion -n 80` and `docker compose logs --tail 80 worker`. Check the engine IDs, license setting, socket permissions and runsc registration. A healthy base worker alone does not establish motion readiness. Keep using **both Compose files** when recreating the worker or the motion socket mount will be lost.

### 7.4 Open and use AVS

On your own computer, replace the SSH key and host below. Keep this terminal open while using the private UI.

```powershell
ssh -i "C:\path\to\avs.pem" -N -L 5173:127.0.0.1:5173 ubuntu@YOUR_SERVER_IP
```

1. Open [http://127.0.0.1:5173](http://127.0.0.1:5173) and sign in with the workspace slug and administrator credentials. If a local AVS instance occupies port 5173, stop that instance before opening the tunnel.
2. In **Create Video**, select a managed hybrid coding provider. Under **Production renderer**, select **Manim** for mathematical animation or **Remotion** for motion graphics. Disable parallel scene coding for these engines. Use **Automatic** to let AVS choose from all eligible renderers.
3. Keep `STUDIO_NO_SPEND=1` during installation and readiness checks. Live generation requires separate spending authorization, configured provider access and a budget. Never put provider keys in the render broker.
4. After authorization, run one short job per engine. Check the selected renderer, preview, source archive, final MP4 and QA report. Disconnect the browser during one run, reconnect and confirm that the same job continued. Closing the SSH tunnel ends browser access while the VM keeps running.

### 7.5 Before unattended or public use

Run the Section 6 checks on the deployed host. Verify backups, restore, resource limits and worker recovery on the actual host. For public access, use a TLS reverse proxy, set `PUBLIC_BASE_URL` to the exact HTTPS origin and set `STUDIO_LOCAL_HTTP=0`. Recreate the affected services with both Compose files. Configure OAuth and start the publisher only when publishing is authorized.

**Documentation status.** The [README](../README.md#running-the-project) covers local startup. The [operator runbook](../operations/RUNBOOK.md) covers isolation, recovery and deployment controls. This guide combines those instructions for a proposed single-host pilot. The Compose configuration has been checked locally. The AWS host and example systemd service have not been deployed or verified.

## 8. Azure hosting for both the application and sandbox

**Recommended Azure pilot** — Use one dedicated Azure Linux VM for the complete stack. This is an alternative to the AWS VM in Section 7. There is no need to purchase both. Start with one production at a time.

| Component | Where it runs | Connection |
|---|---|---|
| AVS web, API, database and production worker | Application Docker engine on the Azure VM | Compose networks and persistent volumes |
| Standard renderer | Private renderer service on the same VM | Shared render socket for the API and worker |
| Manim and Remotion sandbox | Separate private Docker engine on that VM, managed by the Linux motion broker | Only the production worker mounts the motion socket directory |
| User interface | Browser on your laptop | SSH tunnel for the private pilot, HTTPS for a public deployment |

### Azure setup

1. In the [Azure portal](https://portal.azure.com/), create a resource group and a Linux virtual machine. Select your region, Ubuntu Server 24.04 LTS x64, SSH key authentication and [Standard_D8as_v5](https://learn.microsoft.com/en-us/azure/virtual-machines/sizes/general-purpose/dasv5-series) with 8 vCPUs and 32 GiB RAM. Verify regional availability and subscription quota before purchase. Use a persistent managed disk with space for Docker images, database, cache and videos. Start with 256 GiB and monitor disk usage.
2. Restrict SSH to your administrator IP or private network. Do not expose the Docker engine, render services, database, API or port 5173 publicly. Keep the sandbox broker separate from application secrets.
3. Copy the reviewed release to `/opt/avs`. Follow Sections 7.1–7.3 on this Azure VM. The Compose files, image builds and broker settings are the same. Use the default [gVisor systrap platform](https://gvisor.dev/docs/architecture_guide/platforms/) and verify it with the Section 6 tests before running customer workloads.
4. In PowerShell on your laptop, replace the key path, Azure administrator username and VM address. Leave this tunnel running while using the web interface.

```powershell
ssh -i "C:\path\to\avs-azure.pem" -N -L 5173:127.0.0.1:5173 azureuser@YOUR_AZURE_VM_IP
```

Open [AVS](http://127.0.0.1:5173) and follow Section 7.4. No Azure VM address goes into the renderer dropdown. VM hosting does not replace AI provider credentials.

### Estimate and deployment boundary

Using Central India as an example, the [Azure Retail Prices API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices) returned USD 0.222 per hour for Linux pay-as-you-go Standard_D8as_v5. That gives USD 22.20 for 100 hours or USD 162.06 for 730 hours of compute. Disks, backups, IP addresses, network traffic, taxes and AI usage are additional. The earlier USD 150 hosting allowance would not cover continuous operation at this rate. Confirm the current total using the [Azure pricing calculator](https://azure.microsoft.com/en-us/pricing/calculator/). For a temporary pilot, drain jobs and [deallocate the VM](https://learn.microsoft.com/en-us/azure/virtual-machines/states-billing) between sessions. Storage charges can continue and unattended jobs cannot run while deallocated.

**If separate VMs are required**, keep the production worker together with the motion broker. The current API and worker also share a standard renderer socket and local media volumes. A split deployment requires an explicit plan for those dependencies, database connectivity, access controls and recovery. The supplied Compose files do not implement a two-host deployment. A shared VM also shares a host failure boundary. Verify security and capacity before expanding beyond the private pilot.

Azure deployment remains unverified. No Azure resources were provisioned.
