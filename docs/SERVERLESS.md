# Serverless deployment on AWS: explained from zero

This file explains every cloud term used in this project, then how they fit together.
Claude Code: when working on deployment, use this file to explain each step to the user
in plain words, define every new term the first time it appears, and say WHY a service is
used before showing HOW to set it up.

---

## Part 1: the basic ideas

**Cloud**
Renting computers, storage and services from a company (here, Amazon Web Services, AWS)
instead of buying your own. You pay for what you use.

**Server**
A computer that runs your program and answers requests. With a regular server (like EC2),
the computer is on all the time and you pay every hour, even when nobody uses it.

**Serverless**
There are still servers, but you never manage them. You upload code, and AWS runs it only
when something happens (a file upload, a click, an API request). When nothing happens,
nothing runs, and you pay (almost) nothing.
- Good for: apps that are used sometimes, like a portfolio demo.
- Trade-off: each run has time and memory limits.

**Event-driven**
The design style of serverless: "when X happens, run Y".
Example in this project: "when a PDF is uploaded, run the pipeline".

**Stateless**
The code does not remember anything between runs. Everything it needs to keep (files,
progress, results) is saved outside the code, in storage such as S3 or DynamoDB.
That is why our code must never rely on a local `outputs/` folder in production.

**Region**
The physical location of AWS data centers (e.g. `eu-central-1` = Frankfurt).
Pick one region close to you and create every service in it.

**IAM (Identity and Access Management)**
AWS's permission system. It decides who and what can do what.
- **IAM user**: a login for a person (you). Never work with the "root" account.
- **IAM role**: permissions given to a service. Example: "this Lambda may read from this S3 bucket".
- **Least privilege**: give each part only the permissions it really needs.

**ARN**
A unique ID of anything in AWS, e.g. `arn:aws:s3:::my-bucket`. Used when giving permissions.

---

## Part 2: the services we use

**AWS Lambda** (runs our code)
Runs a function when triggered, then stops. Billed per request and per millisecond of run time.
- Max run time: 15 minutes per run.
- Disk: read-only, except the `/tmp` folder.
- We package our code as a **container image** (see Docker below), because our libraries
  (PyMuPDF, LangGraph) are too large for a regular Lambda zip.
- **Cold start**: the first run after a quiet period is slower (a few seconds), because AWS
  has to start the container. Normal and acceptable for this project.

**Amazon S3** (stores files)
Storage for files ("objects") inside folders called **buckets**.
We store: uploaded PDFs, slide images, and results (JSON / Markdown).
S3 can also host a static website (our frontend).

**S3 event notification** (the trigger)
S3 can call a Lambda automatically when a new file arrives. This is what starts the pipeline.

**Amazon DynamoDB** (stores job status)
A serverless database of key-value records. We store one record per job:
`job_id`, status (`processing` / `done` / `failed`), progress (e.g. 12/33 slides), cost.
The web page reads it to show progress.

**Amazon S3 Vectors** (the RAG vector store)
Stores embeddings (lists of numbers that represent meaning) and finds the most similar ones
to a question. Serverless: no database server to run. Replaces Chroma in production.
Chroma is still used locally during development.

**Amazon API Gateway** (the front door to the backend)
Gives our Lambdas a public web address (URL), so the web page can call them.
Example endpoints: `POST /upload-url`, `GET /jobs/{id}`, `POST /ask`.

**Amazon CloudFront** (delivers the website)
A CDN: copies the website to servers around the world so it loads fast, and adds HTTPS.

**Static frontend**
Our Angular + TypeScript app. `ng build` turns it into plain HTML, CSS and JavaScript
files with no server of its own. It lives in S3 and talks to the backend through
API Gateway. Locally the same app talks to a small FastAPI server with the same endpoints.
Streamlit is not used: it needs a server that stays connected, so it cannot run on Lambda.

**Presigned URL**
A temporary, secure link that lets the browser upload a file straight to S3,
without making the bucket public. The backend creates it, the browser uses it.

**AWS Step Functions** (fallback for long decks)
Orchestrates several Lambdas as a workflow, e.g. "map the deck, then explain slides in
parallel, then summarize". Used only if one Lambda run would exceed 15 minutes.

**SSM Parameter Store** (keeps secrets)
Stores the model API key safely. The Lambda reads it at start. The key never appears in code.

**Amazon ECR (Elastic Container Registry)**
Where our container images are stored, so Lambda can use them.

**Amazon CloudWatch** (logs and monitoring)
Collects everything our Lambdas print, and shows errors and run times.

**AWS Budgets** (spending alerts)
Sends an email when spending passes a limit. Set this up first.

**Docker / container image**
A package with our code plus everything it needs (Python, libraries). The same image runs
on a laptop and in Lambda, so "it works on my machine" also means it works in the cloud.

**Infrastructure as Code (IaC)**
Describing all the cloud resources in code files (e.g. AWS SAM, AWS CDK or Terraform)
instead of clicking in the console. One command creates everything; one command deletes
everything. Recommended for this project, in an `infra/` folder.

---

## Part 3: how it all fits together

```
Browser (static page on S3 + CloudFront)
   │ 1. asks for an upload link
   ▼
API Gateway ──► Lambda "upload-url" ──► returns a presigned URL
   │
   │ 2. browser uploads the PDF directly to S3
   ▼
S3 bucket (uploads/) ──3. event──► Lambda "pipeline" (container image)
                                     │ extract → map → explain → critic →
                                     │ transitions → summary → quiz → index
                                     ├─► writes progress to DynamoDB
                                     ├─► writes results to S3 (results/)
                                     └─► writes embeddings to S3 Vectors
Browser ──4. polls──► API Gateway ──► Lambda "status" ──► DynamoDB
Browser ──5. reads results from S3 (through CloudFront)
Browser ──6. asks a question──► API Gateway ──► Lambda "qa" ──► S3 Vectors + model API
```

---

## Part 4: cost on the AWS Free plan

- Serverless costs almost nothing when idle, which suits a portfolio demo.
- Several services have "always free" monthly allowances (e.g. Lambda requests and compute,
  DynamoDB storage). Check the current limits on the AWS Free Tier page before relying on them.
- The model API (Claude) is billed separately by the model provider, not by AWS.
  Set a spending limit in the provider's console.
- Set AWS Budgets ($20, alerts at 50% / 80% / forecasted 100%) before creating anything else.

---

## Part 5: order of setup (week 7)

1. AWS account, MFA, IAM user, AWS Budgets
2. Make the code stateless: all paths from config, outputs to `/tmp` and S3
3. Dockerfile for Lambda, push the image to ECR
4. S3 buckets, DynamoDB table, S3 Vectors index, Parameter Store key
5. Lambdas + IAM roles + S3 trigger
6. API Gateway endpoints
7. Angular build (static files) on S3 + CloudFront
8. Write it all as Infrastructure as Code in `infra/`
9. End-to-end test with a small deck, then a full deck

Each step: explain the terms first, then do it, then check it works.
