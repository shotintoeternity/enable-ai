variable "region" {
  description = "The volume cannot move between regions, so this follows it."
  type        = string
  default     = "us-east-1"
}

variable "volume_name" {
  description = "Name tag of the volume holding the library. Read, never managed by Terraform."
  type        = string
  default     = "enable-ai-library"
}

variable "instance_type" {
  description = "Not burstable: a multi-hour build on a burstable type measures the credits, not the build."
  type        = string
  default     = "m7g.xlarge"
}

variable "root_volume_gb" {
  description = "The root disk holds a toolchain and nothing worth keeping."
  type        = number
  default     = 16
}

variable "ami_owner" {
  description = "Debian's AWS account. The hub images are debootstrapped from the same release."
  type        = string
  default     = "136693071363"
}

variable "ami_name" {
  description = "Debian 12 arm64, matching the builder to the hub architecture."
  type        = string
  default     = "debian-12-arm64-*"
}

variable "key_name" {
  description = "An existing EC2 key pair. Terraform does not create one, because that writes a private key into state."
  type        = string
  default     = "enable-ai-builder"
}

variable "security_group_name" {
  type    = string
  default = "enable-ai-builder-tf"
}

variable "allowed_ip" {
  description = "The single public IPv4 allowed to ssh in. No default: a wrong guess here opens a machine to the internet."
  type        = string
}
