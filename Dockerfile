# The Lambda container image: one image, three handlers (pipeline, upload_url, status).
# Each Lambda picks its handler with CMD (set per function in infra/).
# Build: docker build --platform linux/amd64 --provenance=false -t slide-explainer .

# AWS's own Lambda image: Amazon Linux + Python 3.13 + the client that calls our handler
FROM public.ecr.aws/lambda/python:3.13

# uv, copied from its official image (only the program)
COPY --from=ghcr.io/astral-sh/uv:0.12.1 /uv /bin/uv

# 1. The libraries at the exact versions in uv.lock (the ones the tests ran with).
#    A separate step, so Docker reuses it when only our code changes.
COPY pyproject.toml uv.lock ./
RUN uv export --frozen --no-dev --no-emit-project -o requirements.txt \
    && uv pip install --no-cache --target "${LAMBDA_TASK_ROOT}" -r requirements.txt \
    && rm requirements.txt

# 2. Our code (prompts/*.md included), into the folder Lambda runs from
COPY src/slide_explainer "${LAMBDA_TASK_ROOT}/slide_explainer"

# Lambda can write only to /tmp
ENV SLIDE_EXPLAINER_OUTPUT_DIR=/tmp/outputs

# The default handler; the upload_url and status Lambdas override it
CMD ["slide_explainer.handlers.pipeline.handler"]
