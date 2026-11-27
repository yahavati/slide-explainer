"""AWS Lambda entry points (week 7). Each module has one `handler(event, context)`:

  upload_url.py  POST /upload-url  (browser, through API Gateway): cache check + upload permit
  pipeline.py    a PDF landed in S3 uploads/ (S3 calls it): check the PDF, run the pipeline
  status.py      GET /jobs/{job_id} (browser, through API Gateway): the job card

All three run from the same container image; infra/ picks the handler for each Lambda.
"""
