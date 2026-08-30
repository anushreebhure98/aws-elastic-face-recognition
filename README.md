# Elastic Face Recognition on AWS

An asynchronous face-recognition service with a custom EC2 autoscaler. The system accepts image requests through Flask, buffers work in SQS, scales an inference tier from zero to fifteen workers, and correlates predictions back to callers.

[Read the full case study](https://anushreebhure98.github.io/case-studies/elastic-face-recognition.html)

## Results

- 100% prediction accuracy across a 1,000-image validation workload
- Custom scale-out from 0 to 15 EC2 inference workers
- Scale-to-zero behavior after the request queue drains
- Request and response correlation across asynchronous processing

## Architecture

```mermaid
flowchart LR
    A[Client] --> B[Flask web tier]
    B --> C[(S3 input bucket)]
    B --> D[SQS request queue]
    D --> E[Custom scaling controller]
    E --> F[0-15 EC2 inference workers]
    F --> G[(S3 output bucket)]
    F --> H[SQS response queue]
    H --> B
    B --> A
```

## Repository map

```text
web-tier/
  server.py       Request validation, S3 upload, queue submission, response polling
  controller.py   Queue-aware EC2 scaling loop

app-tier/
  backend.py      Worker lifecycle, inference execution, result persistence
```

## Design decisions

1. **Decouple intake from inference.** SQS allows the web tier to accept bursts without synchronously owning compute capacity.
2. **Scale from observable demand.** Queue depth drives the desired number of workers, bounded at fifteen.
3. **Preserve request identity.** Image names correlate each request with its asynchronous prediction response.
4. **Scale down deliberately.** A cooldown and second queue check protect the transition back to zero workers.

## Configuration

The source contains placeholders rather than credentials. Before running it in an AWS account:

1. Replace `YOUR_ASU_ID` in each module.
2. Provision the request and response queues plus input and output S3 buckets.
3. Prepare tagged app-tier EC2 instances and the inference script expected by `backend.py`.
4. Provide AWS credentials through an IAM role or the standard AWS credential chain.

## Production hardening

For production use, I would replace response-queue polling with explicit correlation IDs and durable result lookup, add dead-letter queues, move infrastructure into IaC, use least-privilege instance roles, and add metrics for queue age, worker startup time, errors, and saturation.
