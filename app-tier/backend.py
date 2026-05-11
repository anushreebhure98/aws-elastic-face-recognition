import boto3
import subprocess
import os

REGION = "us-east-1"
ASU_ID = "YOUR_ASU_ID"
REQUEST_QUEUE = f"{ASU_ID}-req-queue"
RESPONSE_QUEUE = f"{ASU_ID}-resp-queue"
INPUT_BUCKET = f"{ASU_ID}-in-bucket"
OUTPUT_BUCKET = f"{ASU_ID}-out-bucket"

s3 = boto3.client('s3', region_name=REGION)
sqs = boto3.client('sqs', region_name=REGION)
ec2 = boto3.client('ec2', region_name=REGION)

REQUEST_QUEUE_URL = sqs.get_queue_url(QueueName=REQUEST_QUEUE)['QueueUrl']
RESPONSE_QUEUE_URL = sqs.get_queue_url(QueueName=RESPONSE_QUEUE)['QueueUrl']

def get_instance_id():
    import requests
    try:
        response = requests.get('http://169.254.169.254/latest/meta-data/instance-id', timeout=2)
        return response.text
    except:
        return None

def classify_image(image_path):
    result = subprocess.run(['python3', '/home/ec2-user/app/face_recognition.py', image_path], capture_output=True, text=True, timeout=30, cwd='/home/ec2-user/app')
    return result.stdout.strip() if result.stdout.strip() else "unknown"

def process_image(filename):
    local_path = f"/tmp/{filename}"
    s3.download_file(INPUT_BUCKET, filename, local_path)
    prediction = classify_image(local_path)
    image_name = filename.rsplit('.', 1)[0]
    s3.put_object(Bucket=OUTPUT_BUCKET, Key=image_name, Body=prediction)
    sqs.send_message(QueueUrl=RESPONSE_QUEUE_URL, MessageBody=f"{image_name}:{prediction}")
    os.remove(local_path)
    print(f"Processed {filename} -> {prediction}")

def main():
    print("App tier started")
    instance_id = get_instance_id()
    
    while True:
        try:
            response = sqs.receive_message(
                QueueUrl=REQUEST_QUEUE_URL, 
                MaxNumberOfMessages=1, 
                WaitTimeSeconds=5,
                VisibilityTimeout=120
            )
            messages = response.get('Messages', [])
            
            if not messages:
                print("No messages in queue - stopping instance")
                if instance_id:
                    ec2.stop_instances(InstanceIds=[instance_id])
                break
            
            for message in messages:
                process_image(message['Body'])
                sqs.delete_message(QueueUrl=REQUEST_QUEUE_URL, ReceiptHandle=message['ReceiptHandle'])
                
        except Exception as e:
            print(f"Error: {e}")
            break

if __name__ == "__main__":
    main()
