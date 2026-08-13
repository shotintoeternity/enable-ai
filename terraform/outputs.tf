output "instance_id" {
  value = aws_instance.builder.id
}

output "public_ip" {
  value = aws_instance.builder.public_ip
}

output "ssh" {
  value = "ssh -i ~/.ssh/enable-ai-builder.pem admin@${aws_instance.builder.public_ip}"
}

output "library_volume" {
  description = "Read from AWS, not managed here. `terraform destroy` cannot remove it."
  value       = "${data.aws_ebs_volume.library.id} (${data.aws_ebs_volume.library.size} GB, ${data.aws_ebs_volume.library.availability_zone})"
}

output "mount_the_library" {
  description = "Terraform stops at the attachment; the filesystem work stays in the script that already does it safely."
  value       = "scripts/aws_build_machine.sh prepare"
}

output "hourly_cost_note" {
  value = "This instance costs money for as long as it exists. `terraform destroy` removes it and leaves the volume."
}
