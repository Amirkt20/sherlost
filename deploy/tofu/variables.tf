variable "port" {
  description = "Where to open Sherlost on this computer"
  type        = number
  default     = 8080
}

variable "mailbox_port" {
  description = "Where to read the mails that Sherlost sends"
  type        = number
  default     = 8025
}

variable "visitor_rate" {
  description = "Requests per second for one visitor. A load test needs more, because all its visitors come from one computer"
  type        = string
  default     = "40r/s"
}

variable "most_workers" {
  description = "How many workers there can be. Each takes about 1 GB of memory"
  type        = number
  default     = 3
}

variable "version_of_images" {
  description = "Any new text here loads the images again and replaces the copies one by one"
  type        = string
  default     = "1"
}
