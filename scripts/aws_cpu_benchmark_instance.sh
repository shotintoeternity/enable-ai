#!/usr/bin/env bash
set -euo pipefail

AWS_REGION="${AWS_REGION:-us-east-1}"
INSTANCE_TYPE="${INSTANCE_TYPE:-c6i.xlarge}"
AMI_PARAMETER="${AMI_PARAMETER:-/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id}"
SUBNET_ID="${SUBNET_ID:-}"
KEY_NAME="${KEY_NAME:-}"
SECURITY_GROUP_ID="${SECURITY_GROUP_ID:-}"
INSTANCE_ID="${INSTANCE_ID:-}"
VPC_ID="${VPC_ID:-}"
MY_IP="${MY_IP:-}"

usage() {
  cat <<'EOF'
Usage:
  scripts/aws_cpu_benchmark_instance.sh launch
  scripts/aws_cpu_benchmark_instance.sh list
  VPC_ID=vpc-... scripts/aws_cpu_benchmark_instance.sh create-ssh-sg
  INSTANCE_ID=i-... scripts/aws_cpu_benchmark_instance.sh terminate
  SECURITY_GROUP_ID=sg-... scripts/aws_cpu_benchmark_instance.sh delete-sg

Environment:
  AWS_REGION          AWS region. Default: us-east-1
  INSTANCE_TYPE       EC2 type. Default: c6i.xlarge
  AMI_PARAMETER       SSM public AMI parameter. Default: Ubuntu 24.04 amd64 gp3
  SUBNET_ID           Required for launch.
  KEY_NAME            Optional EC2 key pair name.
  SECURITY_GROUP_ID   Optional security group. If omitted, AWS uses the subnet default.
  INSTANCE_ID         Required for terminate.
  VPC_ID              Required for create-ssh-sg.
  MY_IP               Optional public IPv4 for create-ssh-sg. Auto-detected if omitted.
EOF
}

ami_id() {
  aws ssm get-parameter \
    --region "$AWS_REGION" \
    --name "$AMI_PARAMETER" \
    --query 'Parameter.Value' \
    --output text
}

launch() {
  if [ -z "$SUBNET_ID" ]; then
    echo "SUBNET_ID is required for launch" >&2
    return 2
  fi

  local image_id
  image_id="$(ami_id)"

  local args=(
    ec2 run-instances
    --region "$AWS_REGION"
    --image-id "$image_id"
    --count 1
    --instance-type "$INSTANCE_TYPE"
    --subnet-id "$SUBNET_ID"
    --block-device-mappings 'DeviceName=/dev/sda1,Ebs={VolumeSize=64,VolumeType=gp3,DeleteOnTermination=true}'
    --metadata-options 'HttpTokens=required,HttpEndpoint=enabled'
    --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=enable-ai-wp2-cpu-benchmark},{Key=Project,Value=enable-ai},{Key=Task,Value=wp2-cpu-benchmark}]' 'ResourceType=volume,Tags=[{Key=Name,Value=enable-ai-wp2-cpu-benchmark},{Key=Project,Value=enable-ai},{Key=Task,Value=wp2-cpu-benchmark}]'
    --query 'Instances[0].{InstanceId:InstanceId,State:State.Name,ImageId:ImageId,InstanceType:InstanceType,SubnetId:SubnetId}'
    --output table
  )

  if [ -n "$KEY_NAME" ]; then
    args+=(--key-name "$KEY_NAME")
  fi
  if [ -n "$SECURITY_GROUP_ID" ]; then
    args+=(--security-group-ids "$SECURITY_GROUP_ID")
  fi

  aws "${args[@]}"
}

create_ssh_sg() {
  if [ -z "$VPC_ID" ]; then
    echo "VPC_ID is required for create-ssh-sg" >&2
    return 2
  fi
  if [ -z "$MY_IP" ]; then
    MY_IP="$(curl -fsS https://checkip.amazonaws.com | tr -d '\r\n')"
  fi
  if [ -z "$MY_IP" ]; then
    echo "MY_IP could not be detected" >&2
    return 2
  fi

  local group_id
  local group_name
  group_name="enable-ai-wp2-cpu-benchmark-ssh-$(date -u +%Y%m%d%H%M%S)"
  group_id="$(aws ec2 create-security-group \
    --region "$AWS_REGION" \
    --vpc-id "$VPC_ID" \
    --group-name "$group_name" \
    --description "Temporary SSH access for Enable AI WP2 CPU benchmark" \
    --tag-specifications "ResourceType=security-group,Tags=[{Key=Name,Value=${group_name}},{Key=Project,Value=enable-ai},{Key=Task,Value=wp2-cpu-benchmark}]" \
    --query GroupId \
    --output text)"

  aws ec2 authorize-security-group-ingress \
    --region "$AWS_REGION" \
    --group-id "$group_id" \
    --ip-permissions "IpProtocol=tcp,FromPort=22,ToPort=22,IpRanges=[{CidrIp=${MY_IP}/32,Description=benchmark workstation}]" \
    --output text >/dev/null

  printf '%s\n' "$group_id"
}

list_instances() {
  aws ec2 describe-instances \
    --region "$AWS_REGION" \
    --filters \
      Name=tag:Project,Values=enable-ai \
      Name=tag:Task,Values=wp2-cpu-benchmark \
      Name=instance-state-name,Values=pending,running,stopping,stopped \
    --query 'Reservations[].Instances[].{InstanceId:InstanceId,State:State.Name,Type:InstanceType,LaunchTime:LaunchTime,PublicIp:PublicIpAddress,Name:Tags[?Key==`Name`]|[0].Value}' \
    --output table
}

delete_sg() {
  if [ -z "$SECURITY_GROUP_ID" ]; then
    echo "SECURITY_GROUP_ID is required for delete-sg" >&2
    return 2
  fi

  aws ec2 delete-security-group \
    --region "$AWS_REGION" \
    --group-id "$SECURITY_GROUP_ID"
}

terminate() {
  if [ -z "$INSTANCE_ID" ]; then
    echo "INSTANCE_ID is required for terminate" >&2
    return 2
  fi

  aws ec2 terminate-instances \
    --region "$AWS_REGION" \
    --instance-ids "$INSTANCE_ID" \
    --query 'TerminatingInstances[].{InstanceId:InstanceId,Previous:PreviousState.Name,Current:CurrentState.Name}' \
    --output table
}

case "${1:-}" in
  launch)
    launch
    ;;
  list)
    list_instances
    ;;
  create-ssh-sg)
    create_ssh_sg
    ;;
  delete-sg)
    delete_sg
    ;;
  terminate)
    terminate
    ;;
  -h|--help|help|"")
    usage
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac
