# CEO demo guide for V3

## Start the offline showcase

Use a dedicated local workspace and sign in with the administrator credential created for that workspace. See [local setup](../README.md#running-the-project) for origin and service configuration. Run these from the checkout root with the same database settings as the API.

```powershell
uv run alembic upgrade head
uv run python -m studio bootstrap --name "CEO Studio" --email <your-demo-admin-email>
uv run python -m studio seed-ceo-demo --workspace ceo-studio
```

If the workspace already exists, use its existing authorized operator and run only the seed command. For this offline showcase start the API and web UI. Use the pinned Linux inspector image if demonstrating a real upload. Start worker and publisher processes only for authorized production and publishing. The audit used the previously built local image `sha256:290949d026aef1532aeed08a6312ec9cdf8e10354b765f14593ce1abcaf50f6c`.

## Three-to-five minute walkthrough

1. Open Home. Point to **Create video** and **CEO Showcase: Hybrid AI Video Studio** under recent projects.
2. Open Create. Enter a short topic and brief. Under **References**, save the project and upload a small photo or color board. Choose **Composition** and **Inspiration only**. Preview the image, expand **Reference guidance** and save an instruction about what to use and avoid. The new image is selected for the job.
3. Go to **Production**. Show the selected research and coding models, reasoning where supported, spend cap and **Check setup**. Choose **Self-Managed OpenAI** to make **Motion hierarchy** selectable. A missing connection produces a real setup error. Continue the walkthrough with the seeded project.
4. Open the showcase project and select **Editor**. Play the video, click a scene or its frame span and watch the corresponding seek. In **Plan an edit**, enter `Add title graphic 'Firefly field notes'`. Choose Basic rules, select **Plan basic edit**, read the operation and cost, and select **Execute edit & render version**. Expand **Compare** to see both revisions.
5. Open the rendered version in Review. Show the exact video, QA and the approval target. Open **Publishing** to show destination setup and publication status. The demo videos are labeled **Demo / seeded local artifact**.

The disposable audit used the local web app on [port 4184](http://127.0.0.1:4184). To demonstrate under your own account, use the same steps in an authorized workspace or follow the setup above. The seeded run and isolated media upload consume no provider credits.
