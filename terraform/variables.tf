variable "region" {
  type    = string
  default = "eu-north-1"
}

variable "project" {
  type    = string
  default = "spotify-lab"
}

variable "db_name" {
  type    = string
  default = "spotify"
}

variable "db_user" {
  type    = string
  default = "spotify_user"
}

variable "db_password" {
  type      = string
  sensitive = true
}

variable "image_tag" {
  type    = string
  default = "latest"
}