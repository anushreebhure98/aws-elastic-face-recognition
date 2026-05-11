from flask import Flask, request, Response
from werkzeug.utils import secure_filename
import boto3
import time
import random

REGION = "us-east-1"
ASU_ID = "YOUR_ASU_ID"

REQUEST_QUEUE = f"{ASU_ID}-req-queue"
RESPONSE_QUEUE = f"{ASU_ID}-resp-queue"
INPUT_BUCKET = f"{ASU_ID}-in-bucket"

s3 = boto3.client('s3', region_name=REGION)
sqs = boto3.client('sqs', region_name=REGION)

def get_queue_url(queue_name):
    response = sqs.get_queue_url(QueueName=queue_name)
    return response['QueueUrl']

REQUEST_QUEUE_URL = get_queue_url(REQUEST_QUEUE)
RESPONSE_QUEUE_URL = get_queue_url(RESPONSE_QUEUE)

app = Flask(__name__)

def wait_for_response(image_name_without_ext, timeout=180):
    start_time = time.time()
    poll_interval = 0.2
    
    while time.time() - start_time < timeout:
        try:
            response = sqs.receive_message(
                QueueUrl=RESPONSE_QUEUE_URL,
                MaxNumberOfMessages=10,
                WaitTimeSeconds=5,
                VisibilityTimeout=30
            )
            
            messages = response.get('Messages', [])
            
            for message in messages:
                body = message['Body']
                receipt_handle = message['ReceiptHandle']
                
                parts = body.split(':', 1)
                if len(parts) == 2:
                    msg_image_name, prediction = parts
                    
                    if msg_image_name == image_name_without_ext:
                        sqs.delete_message(
                            QueueUrl=RESPONSE_QUEUE_URL,
                            ReceiptHandle=receipt_handle
                        )
                        return prediction
                    else:
                        try:
                            sqs.change_message_visibility(
                                QueueUrl=RESPONSE_QUEUE_URL,
                                ReceiptHandle=receipt_handle,
                                VisibilityTimeout=0
                            )
                        except:
                            pass
            
            time.sleep(poll_interval + random.uniform(0, 0.1))
            
        except Exception as e:
            print(f"Polling error: {e}")
            time.sleep(poll_interval)
    
    raise TimeoutError(f"No response received for {image_name_without_ext} within {timeout}s")

@app.post("/")
def handle_request():
    if "inputFile" not in request.files:
        return Response("inputFile missing", status=400, mimetype="text/plain")
    
    f = request.files["inputFile"]
    filename = secure_filename(f.filename)
    
    if not filename:
        return Response("Invalid filename", status=400, mimetype="text/plain")
    
    file_data = f.read()
    
    try:
        s3.put_object(Bucket=INPUT_BUCKET, Key=filename, Body=file_data)
    except Exception as e:
        return Response(f"S3 upload failed: {e}", status=500, mimetype="text/plain")
    
    try:
        sqs.send_message(
            QueueUrl=REQUEST_QUEUE_URL,
            MessageBody=filename
        )
    except Exception as e:
        return Response(f"Queue send failed: {e}", status=500, mimetype="text/plain")
    
    try:
        image_name = filename.rsplit('.', 1)[0]
        prediction = wait_for_response(image_name, timeout=180)
        result = f"{image_name}:{prediction}"
        return Response(result, status=200, mimetype="text/plain")
        
    except TimeoutError as e:
        return Response(str(e), status=504, mimetype="text/plain")
    except Exception as e:
        return Response(f"Error: {e}", status=500, mimetype="text/plain")

if __name__ == "__main__":
    app.run(host='0.0.0.0', port=8000, debug=False, threaded=True)
