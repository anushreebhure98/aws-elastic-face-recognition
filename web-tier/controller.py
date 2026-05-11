import boto3
import time

REGION = "us-east-1"
ASU_ID = "YOUR_ASU_ID"

REQUEST_QUEUE = f"{ASU_ID}-req-queue"
MAX_INSTANCES = 15
SCALE_DOWN_COOLDOWN = 2

sqs = boto3.client('sqs', region_name=REGION)
ec2 = boto3.client('ec2', region_name=REGION)

REQUEST_QUEUE_URL = sqs.get_queue_url(QueueName=REQUEST_QUEUE)['QueueUrl']

def get_queue_length():
    attrs = sqs.get_queue_attributes(
        QueueUrl=REQUEST_QUEUE_URL,
        AttributeNames=['ApproximateNumberOfMessages', 'ApproximateNumberOfMessagesNotVisible']
    )['Attributes']
    visible = int(attrs.get('ApproximateNumberOfMessages', '0'))
    inflight = int(attrs.get('ApproximateNumberOfMessagesNotVisible', '0'))
    return visible + inflight

def get_app_tier_instances():
    response = ec2.describe_instances(
        Filters=[
            {'Name': 'tag:Name', 'Values': ['app-tier-instance-*']},
            {'Name': 'instance-state-name', 'Values': ['pending', 'running', 'stopping', 'stopped']}
        ]
    )
    instances = []
    for reservation in response['Reservations']:
        for instance in reservation['Instances']:
            instances.append({
                'id': instance['InstanceId'],
                'state': instance['State']['Name'],
                'name': next((tag['Value'] for tag in instance.get('Tags', []) if tag['Key'] == 'Name'), 'unknown')
            })
    return instances

def get_running_instances(instances):
    return [i for i in instances if i['state'] in ['pending', 'running']]

def get_stopped_instances(instances):
    return [i for i in instances if i['state'] == 'stopped']

def start_instances(count):
    if count <= 0:
        return []
    stopped = get_stopped_instances(get_app_tier_instances())
    to_start = stopped[:count]
    if not to_start:
        print(f"Warning: Wanted to start {count} instances, but none are stopped")
        return []
    instance_ids = [i['id'] for i in to_start]
    print(f"Starting {len(instance_ids)} instances: {[i['name'] for i in to_start]}")
    ec2.start_instances(InstanceIds=instance_ids)
    return instance_ids

def main():
    print("Auto-scaling controller started")
    print(f"Monitoring queue: {REQUEST_QUEUE}")
    
    queue_empty_since = None
    
    while True:
        try:
            queue_length = get_queue_length()
            all_instances = get_app_tier_instances()
            running_instances = get_running_instances(all_instances)
            num_running = len(running_instances)
            
            print(f"Status: Queue={queue_length}, Running={num_running}")
            
            if queue_length == 0 and num_running > 0:
                current_time = time.time()
                if queue_empty_since is None:
                    queue_empty_since = current_time
                    print(f"Queue empty - starting {SCALE_DOWN_COOLDOWN}s cooldown")
                else:
                    elapsed = current_time - queue_empty_since
                    if elapsed >= SCALE_DOWN_COOLDOWN:
                        if get_queue_length() == 0:
                            print(f"Scaling down: stopping all {num_running} instances")
                            instance_ids = [i['id'] for i in running_instances]
                            if instance_ids:
                                ec2.stop_instances(InstanceIds=instance_ids)
                        queue_empty_since = None
            
            elif queue_length > 0:
                queue_empty_since = None
                target = min(MAX_INSTANCES, queue_length)
                needed = max(0, target - num_running)
                if needed > 0:
                    print(f"Scaling up: need {needed} more instances (queue={queue_length})")
                    start_instances(needed)
                    time.sleep(8)

            time.sleep(1.5)
            
        except KeyboardInterrupt:
            print("\nController stopped by user")
            break
        except Exception as e:
            print(f"Error in control loop: {e}")
            time.sleep(5)

if __name__ == "__main__":
    main()
