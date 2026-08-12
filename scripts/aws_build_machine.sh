#!/usr/bin/env bash
#
# Provision the machine corpus builds run on, and keep its storage when the machine goes away.
#
# The split is the whole point. The volume is created by one subcommand and destroyed by
# another that nothing else calls; the instance is created and terminated freely. A corpus
# takes hours to fetch and costs nothing to keep; an instance costs money every hour it exists
# and holds nothing worth keeping. So `terminate` never touches the volume, and `destroy-volume`
# is a separate word somebody has to type on purpose.
#
# Sizing is in docs/BUILD_MACHINE.md, and the fetch itself refuses to start if the destination
# cannot hold what is being asked for -- see scripts/fetch_gutenberg_mirror.py.

set -euo pipefail

AWS_REGION="${AWS_REGION:-us-east-1}"
AVAILABILITY_ZONE="${AVAILABILITY_ZONE:-us-east-1a}"
# 200 GB: 84 GB for the archive and everything built over it, a model shelf at the 8B ceiling
# MODEL_TIERS records, image artifacts, and slack. The arithmetic is in docs/BUILD_MACHINE.md.
VOLUME_SIZE_GB="${VOLUME_SIZE_GB:-200}"
# Not a burstable type: a multi-hour build on one runs out of CPU credits partway through and
# finishes slowly, which does not fail -- it just produces a bad measurement of how long a build
# takes. 16 GiB is for debootstrap and qemu image builds rather than for indexing. arm64 keeps
# the builder the same architecture as the hub images it produces.
INSTANCE_TYPE="${INSTANCE_TYPE:-m7g.xlarge}"
ROOT_VOLUME_GB="${ROOT_VOLUME_GB:-16}"
# Debian 12 arm64, the same distribution the hub image is debootstrapped from.
AMI_OWNER="${AMI_OWNER:-136693071363}"
AMI_NAME="${AMI_NAME:-debian-12-arm64-*}"
AMI_ID="${AMI_ID:-}"
KEY_NAME="${KEY_NAME:-enable-ai-builder}"
KEY_FILE="${KEY_FILE:-$HOME/.ssh/enable-ai-builder.pem}"
SECURITY_GROUP_NAME="${SECURITY_GROUP_NAME:-enable-ai-builder-ssh}"
VOLUME_NAME="${VOLUME_NAME:-enable-ai-library}"
MOUNT_POINT="${MOUNT_POINT:-/library}"
FS_LABEL="${FS_LABEL:-enable-ai-lib}"
MY_IP="${MY_IP:-}"
PROJECT_TAG="enable-ai"

usage() {
  cat <<'EOF'
Usage:
  scripts/aws_build_machine.sh create-volume     # the storage that outlives everything
  scripts/aws_build_machine.sh launch            # instance, key, security group, attach
  scripts/aws_build_machine.sh prepare           # filesystem, mount, toolchain, checkout
  scripts/aws_build_machine.sh verify            # run the test suite on the machine
  scripts/aws_build_machine.sh status
  scripts/aws_build_machine.sh ssh [command...]
  scripts/aws_build_machine.sh terminate         # instance only; the volume survives
  scripts/aws_build_machine.sh destroy-volume    # deletes the library. Asks first.

Environment:
  AWS_REGION         Default: us-east-1
  AVAILABILITY_ZONE  Volume and instance must share one. Default: us-east-1a
  VOLUME_SIZE_GB     Default: 200. gp3 grows online later; it cannot shrink.
  INSTANCE_TYPE      Default: m7g.xlarge
  KEY_FILE           Where the private key is written. Default: ~/.ssh/enable-ai-builder.pem
  MY_IP              Public IPv4 allowed to ssh in. Auto-detected if omitted.
EOF
}

aws_ec2() { aws ec2 --region "$AWS_REGION" "$@"; }

tagged_volume_id() {
  aws_ec2 describe-volumes \
    --filters "Name=tag:Name,Values=$VOLUME_NAME" "Name=status,Values=available,in-use" \
    --query 'Volumes[0].VolumeId' --output text 2>/dev/null | grep -v '^None$' || true
}

running_instance_id() {
  aws_ec2 describe-instances \
    --filters "Name=tag:Project,Values=$PROJECT_TAG" "Name=tag:Role,Values=corpus-build" \
              "Name=instance-state-name,Values=pending,running,stopping,stopped" \
    --query 'Reservations[0].Instances[0].InstanceId' --output text 2>/dev/null \
    | grep -v '^None$' || true
}

instance_ip() {
  aws_ec2 describe-instances --instance-ids "$1" \
    --query 'Reservations[0].Instances[0].PublicIpAddress' --output text
}

require() {
  if [ -z "${2:-}" ]; then
    echo "$1" >&2
    exit 2
  fi
}

cmd_create_volume() {
  local existing
  existing="$(tagged_volume_id)"
  if [ -n "$existing" ]; then
    echo "volume already exists: $existing"
    return 0
  fi
  local volume_id
  volume_id="$(aws_ec2 create-volume \
    --availability-zone "$AVAILABILITY_ZONE" \
    --size "$VOLUME_SIZE_GB" \
    --volume-type gp3 \
    --tag-specifications \
      "ResourceType=volume,Tags=[{Key=Name,Value=$VOLUME_NAME},{Key=Project,Value=$PROJECT_TAG},{Key=Role,Value=corpus-build}]" \
    --query 'VolumeId' --output text)"
  aws_ec2 wait volume-available --volume-ids "$volume_id"
  echo "created $volume_id: ${VOLUME_SIZE_GB} GB gp3 in $AVAILABILITY_ZONE"
  echo "standing cost about USD $(printf '%.2f' "$(echo "$VOLUME_SIZE_GB * 0.08" | bc -l)")/month at the us-east-1 gp3 rate."
}

cmd_launch() {
  local volume_id
  volume_id="$(tagged_volume_id)"
  require "no volume yet: run create-volume first" "$volume_id"

  local existing
  existing="$(running_instance_id)"
  if [ -n "$existing" ]; then
    echo "instance already exists: $existing ($(instance_ip "$existing"))"
    return 0
  fi

  if [ -z "$AMI_ID" ]; then
    AMI_ID="$(aws_ec2 describe-images --owners "$AMI_OWNER" \
      --filters "Name=name,Values=$AMI_NAME" "Name=state,Values=available" \
      --query 'reverse(sort_by(Images,&CreationDate))[0].ImageId' --output text)"
  fi

  if ! aws_ec2 describe-key-pairs --key-names "$KEY_NAME" >/dev/null 2>&1; then
    mkdir -p "$(dirname "$KEY_FILE")"
    aws_ec2 create-key-pair --key-name "$KEY_NAME" \
      --query 'KeyMaterial' --output text > "$KEY_FILE"
    chmod 600 "$KEY_FILE"
    echo "wrote a new private key to $KEY_FILE"
  fi

  [ -n "$MY_IP" ] || MY_IP="$(curl -fsS https://checkip.amazonaws.com | tr -d '[:space:]')"
  require "could not detect a public IP; set MY_IP=x.x.x.x" "$MY_IP"

  local group_id
  group_id="$(aws_ec2 describe-security-groups --group-names "$SECURITY_GROUP_NAME" \
    --query 'SecurityGroups[0].GroupId' --output text 2>/dev/null || true)"
  if [ -z "$group_id" ] || [ "$group_id" = "None" ]; then
    group_id="$(aws_ec2 create-security-group --group-name "$SECURITY_GROUP_NAME" \
      --description "ssh to the enable-ai corpus build machine" --query 'GroupId' --output text)"
  fi
  # One address, not the internet. Re-authorising the same rule is not an error worth stopping for.
  aws_ec2 authorize-security-group-ingress --group-id "$group_id" \
    --protocol tcp --port 22 --cidr "$MY_IP/32" >/dev/null 2>&1 || true

  local subnet_id
  subnet_id="$(aws_ec2 describe-subnets \
    --filters "Name=availability-zone,Values=$AVAILABILITY_ZONE" "Name=default-for-az,Values=true" \
    --query 'Subnets[0].SubnetId' --output text)"

  local instance_id
  instance_id="$(aws_ec2 run-instances \
    --image-id "$AMI_ID" --instance-type "$INSTANCE_TYPE" \
    --key-name "$KEY_NAME" --security-group-ids "$group_id" --subnet-id "$subnet_id" \
    --associate-public-ip-address \
    --block-device-mappings "DeviceName=/dev/xvda,Ebs={VolumeSize=$ROOT_VOLUME_GB,VolumeType=gp3,DeleteOnTermination=true}" \
    --tag-specifications \
      "ResourceType=instance,Tags=[{Key=Name,Value=enable-ai-builder},{Key=Project,Value=$PROJECT_TAG},{Key=Role,Value=corpus-build}]" \
    --query 'Instances[0].InstanceId' --output text)"
  aws_ec2 wait instance-running --instance-ids "$instance_id"

  # DeleteOnTermination=false is the default for an attached volume, and is set anyway: this
  # flag is the difference between a library that survives the instance and one that does not.
  aws_ec2 attach-volume --volume-id "$volume_id" --instance-id "$instance_id" \
    --device /dev/sdf >/dev/null
  aws_ec2 wait volume-in-use --volume-ids "$volume_id"
  aws_ec2 modify-instance-attribute --instance-id "$instance_id" \
    --block-device-mappings "DeviceName=/dev/sdf,Ebs={DeleteOnTermination=false}"

  echo "$instance_id at $(instance_ip "$instance_id"), $volume_id attached"
  echo "instance costs money for as long as it exists. terminate when the build is done."
}

ssh_to() {
  local instance_id ip
  instance_id="$(running_instance_id)"
  require "no instance running" "$instance_id"
  ip="$(instance_ip "$instance_id")"
  ssh -i "$KEY_FILE" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15 \
    "admin@$ip" "$@"
}

cmd_prepare() {
  local volume_id
  volume_id="$(tagged_volume_id)"
  require "no volume" "$volume_id"
  local serial="${volume_id//-/}"

  ssh_to "sudo bash -euo pipefail -s" <<EOF
device=/dev/disk/by-id/nvme-Amazon_Elastic_Block_Store_${serial}
for _ in \$(seq 1 30); do [ -e "\$device" ] && break; sleep 1; done
[ -e "\$device" ] || { echo "attached volume did not appear as \$device" >&2; exit 1; }

# Only make a filesystem on a blank volume. The whole design is that this disk carries a
# library between instances, so a prepare that reformats it would be the one unrecoverable bug.
if ! blkid "\$device" >/dev/null 2>&1; then
  # -m 0: no reserved blocks. Reserved space protects a root filesystem from a full disk; this
  # one holds a corpus, and 5% of 200 GB is 10 GB of library nobody can use.
  mkfs.ext4 -m 0 -L $FS_LABEL "\$device"
  echo "made a new ext4 filesystem on \$device"
else
  echo "filesystem already present: \$(blkid -o value -s TYPE "\$device"), label \$(blkid -o value -s LABEL "\$device")"
fi

mkdir -p $MOUNT_POINT
mountpoint -q $MOUNT_POINT || mount "\$device" $MOUNT_POINT
chown admin:admin $MOUNT_POINT

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq git rsync python3-venv python3-pip sqlite3 make >/dev/null
echo "prepared:"
df -h $MOUNT_POINT | tail -1
EOF
}

cmd_verify() {
  # The working tree rather than a clone: the point of running the suite over there is to test
  # what is about to be built, which includes whatever is not committed yet. Build outputs and
  # the local virtualenv stay here -- an arm64 machine has to make its own.
  local instance_id ip
  instance_id="$(running_instance_id)"
  require "no instance running" "$instance_id"
  ip="$(instance_ip "$instance_id")"
  ssh_to "mkdir -p $MOUNT_POINT/enable-ai"
  rsync -a --delete \
    --exclude '.git' --exclude '.venv' --exclude '.build' --exclude 'dist' \
    --exclude '__pycache__' --exclude '*.egg-info' \
    -e "ssh -i $KEY_FILE -o StrictHostKeyChecking=accept-new" \
    ./ "admin@$ip:$MOUNT_POINT/enable-ai/"
  ssh_to "cd $MOUNT_POINT/enable-ai && make test && echo '--- machine ---' && uname -srm && python3 --version && nproc && free -g | head -2 && df -h $MOUNT_POINT | tail -1"
}

cmd_status() {
  local volume_id instance_id
  volume_id="$(tagged_volume_id)"
  instance_id="$(running_instance_id)"
  echo "volume:   ${volume_id:-none}"
  if [ -n "$volume_id" ]; then
    aws_ec2 describe-volumes --volume-ids "$volume_id" \
      --query 'Volumes[0].[Size,VolumeType,State,AvailabilityZone,Attachments[0].InstanceId]' \
      --output text
  fi
  echo "instance: ${instance_id:-none}"
  if [ -n "$instance_id" ]; then
    aws_ec2 describe-instances --instance-ids "$instance_id" \
      --query 'Reservations[0].Instances[0].[InstanceType,State.Name,PublicIpAddress,LaunchTime]' \
      --output text
  fi
}

cmd_terminate() {
  local instance_id
  instance_id="$(running_instance_id)"
  require "no instance to terminate" "$instance_id"
  aws_ec2 terminate-instances --instance-ids "$instance_id" >/dev/null
  aws_ec2 wait instance-terminated --instance-ids "$instance_id"
  echo "terminated $instance_id"
  echo "volume $(tagged_volume_id) is still here, with everything on it."
}

cmd_destroy_volume() {
  local volume_id
  volume_id="$(tagged_volume_id)"
  require "no volume" "$volume_id"
  echo "This deletes $volume_id and the library on it. There is no undo."
  read -r -p "Type the volume id to confirm: " typed
  [ "$typed" = "$volume_id" ] || { echo "not confirmed"; exit 1; }
  aws_ec2 delete-volume --volume-id "$volume_id"
  echo "deleted $volume_id"
}

case "${1:-}" in
  create-volume) cmd_create_volume ;;
  launch) cmd_launch ;;
  prepare) cmd_prepare ;;
  verify) cmd_verify ;;
  status) cmd_status ;;
  ssh) shift; ssh_to "$@" ;;
  terminate) cmd_terminate ;;
  destroy-volume) cmd_destroy_volume ;;
  *) usage; exit 2 ;;
esac
