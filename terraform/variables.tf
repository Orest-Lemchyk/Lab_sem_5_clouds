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

variable "min_capacity" {
  description = "Мінімальна кількість екземплярів (tasks) сервісу"
  type        = number
  default     = 1
}

variable "max_capacity" {
  description = "Максимальна кількість екземплярів (за умовою лаби - не більше 4)"
  type        = number
  default     = 4

  validation {
    condition     = var.max_capacity >= 1 && var.max_capacity <= 4
    error_message = "max_capacity має бути від 1 до 4 (обмеження лабораторної роботи 2)."
  }
}

variable "cpu_target" {
  description = "Цільове середнє завантаження CPU (%), яке політика намагається підтримувати"
  type        = number
  default     = 60
}

variable "scale_out_cooldown" {
  description = "Період стабілізації після додавання екземплярів (с)"
  type        = number
  default     = 60
}

variable "scale_in_cooldown" {
  description = "Період стабілізації після вилучення екземплярів (с)"
  type        = number
  default     = 300
}
