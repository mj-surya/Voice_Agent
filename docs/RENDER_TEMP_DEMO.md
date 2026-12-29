# Temporary demo on Render

This Blueprint deploys a React frontend, FastAPI backend, and PostgreSQL database. The frontend server proxies `/api` requests to the backend so login cookies stay same-origin. There is no Docker or Python virtual environment.

## Free demo limits

- Free web services sleep after 15 minutes without requests; the first visit after sleep can take about a minute to wake up.
- Free PostgreSQL expires 30 days after creation and has no managed backups. Export data before the expiration date.
- The app runs Celery jobs inline because no Redis or worker is created. Periodic background schedules are inactive.
- Uploaded knowledge files are on an ephemeral filesystem and can disappear on restart or deploy.
- Render Free blocks outbound SMTP ports 25, 465, and 587. This Blueprint uses the console email backend, so verification and invitation emails are logged by the API and are not delivered. The user can still register and use the app for a demo.
- Set the ElevenLabs and Exotel secrets in Render if the demo needs those integrations. Without them, their screens show the services as unavailable. Don’t put provider credentials in this file or commit a `.env` file.

## Deploy from GitHub

1. Commit and push the project, including `render.yaml`, to the GitHub repository.
2. In Render, choose **New → Blueprint** and connect the repository and `main` branch.
3. Review the three new resources: `auralink-demo-api`, `auralink-demo-web`, and `auralink-demo-db`. They use Free plans in Singapore.
4. Enter the ElevenLabs and Exotel values when Render asks for the `sync: false` variables. Set `EXOTEL_TRIAL_NUMBER` to the trial caller ID listed in that Exotel account. Leave the optional webhook secret blank only if its webhook isn’t configured. Never paste `.env` into GitHub.
5. Apply the Blueprint and wait for both services to deploy. The API runs database migrations at startup.
6. Open the `auralink-demo-web` URL. Register your demo owner account. Email delivery is disabled on the free setup, but registration still starts a signed-in session.
7. Verify `/api/v1/health/ready` on the API service. It should report the database as `ok` and the queue as `inline`.

## Remove the demo

When the demo is over, delete the Blueprint’s web services and database from Render. Export any demo data you want to keep before deleting the database.
