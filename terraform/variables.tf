variable "region" {
  type    = string
  default = "eu-north-1"
}

variable "project" {
  type    = string
  default = "sensors-lab"
}

variable "api_key" {
  description = "Ключ доступу до API (заголовок x-api-key)"
  type        = string
  sensitive   = true

  validation {
    condition     = length(var.api_key) >= 16
    error_message = "api_key має містити щонайменше 16 символів."
  }
}

variable "db_name" {
  type    = string
  default = "sensors"
}

variable "db_user" {
  type    = string
  default = "sensors_user"
}

variable "db_password" {
  type      = string
  sensitive = true
}

variable "processor_max_concurrency" {
  description = "Максимум одночасних викликів функції-обробника (обмежує кількість з'єднань до бази)"
  type        = number
  default     = 5

  validation {
    condition     = var.processor_max_concurrency >= 2 && var.processor_max_concurrency <= 20
    error_message = "processor_max_concurrency має бути від 2 до 20."
  }
}

variable "queue_max_receive_count" {
  description = "Скільки разів повідомлення повертається в чергу, перш ніж потрапити в чергу недоставлених"
  type        = number
  default     = 3
}

variable "log_retention_days" {
  type    = number
  default = 7
}
