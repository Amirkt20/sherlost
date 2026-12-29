# A whole Kubernetes cluster on your own computer, with Sherlost on it, written down as text.
#
#   docker compose build front api worker demo      makes the images
#   tofu init && tofu apply                         makes the rest, or repairs what is different from this file
#   tofu destroy                                    takes everything away again
#
# For a cluster in the cloud, only the first two blocks change. The chart stays the same.

terraform {
  required_version = ">= 1.8"
  required_providers {
    kind = { source = "tehcyx/kind", version = "~> 0.9" }
    helm = { source = "hashicorp/helm", version = "~> 3.0" }
  }
}

resource "kind_cluster" "here" {
  name           = "sherlost"
  wait_for_ready = true

  kind_config {
    kind        = "Cluster"
    api_version = "kind.x-k8s.io/v1alpha4"

    node {
      role = "control-plane"
      extra_port_mappings { # the app
        container_port = 30080
        host_port      = var.port
        listen_address = "127.0.0.1"
      }
      extra_port_mappings { # the test mailbox
        container_port = 30025
        host_port      = var.mailbox_port
        listen_address = "127.0.0.1"
      }
    }
  }
}

provider "helm" {
  kubernetes = {
    host                   = kind_cluster.here.endpoint
    cluster_ca_certificate = kind_cluster.here.cluster_ca_certificate
    client_certificate     = kind_cluster.here.client_certificate
    client_key             = kind_cluster.here.client_key
  }
}

# The images come from this computer, not from the internet.
resource "terraform_data" "images" {
  triggers_replace = [kind_cluster.here.id, var.version_of_images]
  provisioner "local-exec" {
    command = "kind load docker-image --name ${kind_cluster.here.name} sherlost/front sherlost/api sherlost/worker sherlost/demo"
  }
}

# Tells how busy each copy is. The web app is scaled by that.
resource "helm_release" "metrics" {
  name       = "metrics-server"
  namespace  = "kube-system"
  repository = "https://kubernetes-sigs.github.io/metrics-server/"
  chart      = "metrics-server"
  set        = [{ name = "args[0]", value = "--kubelet-insecure-tls" }] # the certificates of a cluster on a laptop are home-made
}

# Tells how long the waiting line is. The workers are scaled by that.
resource "helm_release" "keda" {
  name             = "keda"
  namespace        = "keda"
  create_namespace = true
  repository       = "https://kedacore.github.io/charts"
  chart            = "keda"
  version          = "2.21.2"
}

resource "helm_release" "sherlost" {
  depends_on = [terraform_data.images, helm_release.metrics, helm_release.keda]
  name       = "sherlost"
  chart      = "${path.module}/../chart"
  timeout    = 420

  values = [yamlencode({
    url   = "http://localhost:${var.port}"
    demo  = true
    front = { nodePort = 30080, visitorRate = var.visitor_rate, resources = { requests = { cpu = "10m" } } }
    mail  = { testMailbox = true, nodePort = 30025, testMailboxUrl = "http://localhost:${var.mailbox_port}" }
    images = {
      front = "sherlost/front:latest", api = "sherlost/api:latest", worker = "sherlost/worker:latest", demo = "sherlost/demo:latest"
    }
    # One small computer has to hold everything, so each copy asks for little. In a real cluster it is more.
    api    = { max = 4, resources = { requests = { cpu = "50m" } } }
    worker = { max = var.most_workers, resources = { requests = { cpu = "50m", memory = "700Mi" } } }
    stores = { cpu = "20m" }
  })]

  # A new version of the images has the same name here, so this note is what makes Kubernetes look again.
  set = [{ name = "imagesVersion", value = var.version_of_images, type = "string" }]
}
