##
# The build machine, declared. The volume is deliberately not in here.
#
# `scripts/aws_build_machine.sh` exists because of one design decision: the storage outlives
# the compute. A corpus takes hours to fetch and costs USD 16 a month to keep; an instance
# costs money every hour it exists and holds nothing worth keeping. So the script creates the
# volume from one subcommand and destroys it from another that nothing else calls.
#
# Terraform is hostile to that arrangement by default, and this is the whole reason to read
# this file before running it. `terraform destroy` destroys everything in state. If the 200 GB
# volume holding the Project Gutenberg archive were a `resource` here, one command in the wrong
# directory would delete the library -- silently, and with a plan output that looks routine.
#
# So the volume is a `data` source. Terraform reads it, attaches an instance to it, and has no
# verb that can remove it. `terraform destroy` here does exactly what
# `aws_build_machine.sh terminate` does: it takes the machine away and leaves the library.
#
# Creating the volume in the first place stays where it is, in the script, as a thing somebody
# types on purpose:
#
#   scripts/aws_build_machine.sh create-volume
#
# This configuration has been written and reviewed. It has NOT been applied -- the instance it
# would create already exists, made by the script, and creating paid resources is the owner's
# call rather than something to do while demonstrating a config. Treat it as unproven until
# someone has run `terraform apply` and said so here.
##

terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.region
}

##
# The library. Read, never managed.
#
# Looked up by tag rather than by id so that this matches whatever `create-volume` made, and
# fails loudly if there is no such volume rather than quietly creating an empty one.
##
data "aws_ebs_volume" "library" {
  filter {
    name   = "tag:Name"
    values = [var.volume_name]
  }

  filter {
    name   = "status"
    values = ["available", "in-use"]
  }
}

data "aws_ami" "debian" {
  most_recent = true
  owners      = [var.ami_owner]

  filter {
    name   = "name"
    values = [var.ami_name]
  }

  filter {
    name   = "state"
    values = ["available"]
  }
}

data "aws_subnet" "build" {
  availability_zone = data.aws_ebs_volume.library.availability_zone
  default_for_az    = true
}

data "aws_vpc" "default" {
  default = true
}

##
# One address, not the internet. The build machine has no reason to accept ssh from anywhere
# other than the person driving it.
##
resource "aws_security_group" "builder" {
  name        = var.security_group_name
  description = "ssh to the enable-ai corpus build machine"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description = "ssh from one address"
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = ["${var.allowed_ip}/32"]
  }

  egress {
    description = "the build fetches a mirror, a model and packages"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = local.tags
}

resource "aws_instance" "builder" {
  # Not a burstable type. A multi-hour build on one runs out of CPU credits partway through
  # and finishes slowly, which does not fail -- it produces a bad measurement of how long a
  # build takes. See docs/BUILD_MACHINE.md.
  instance_type = var.instance_type
  ami           = data.aws_ami.debian.id
  key_name      = var.key_name
  subnet_id     = data.aws_subnet.build.id

  vpc_security_group_ids      = [aws_security_group.builder.id]
  associate_public_ip_address = true

  root_block_device {
    volume_size           = var.root_volume_gb
    volume_type           = "gp3"
    delete_on_termination = true
  }

  tags = merge(local.tags, { Name = "enable-ai-builder" })
}

##
# The attachment is the only thing here that touches the volume, and it is the reason to be
# careful even so.
#
# `skip_destroy = true` means tearing down the instance does not ask AWS to detach first.
# Terminating an instance detaches its volumes anyway, and a detach racing a termination is
# how a filesystem gets marked unclean. The library is worth more than a tidy destroy plan.
##
resource "aws_volume_attachment" "library" {
  device_name  = "/dev/sdf"
  volume_id    = data.aws_ebs_volume.library.id
  instance_id  = aws_instance.builder.id
  skip_destroy = true
}

locals {
  tags = {
    Project = "enable-ai"
    Role    = "corpus-build"
  }
}
