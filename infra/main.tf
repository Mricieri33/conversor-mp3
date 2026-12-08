# One free-tier VM that runs the container. Nothing is open to the internet:
# the only ingress is SSH through Google's Identity-Aware Proxy (IAP).

resource "google_project_service" "apis" {
  for_each = toset(["compute.googleapis.com", "iap.googleapis.com"])

  service            = each.value
  disable_on_destroy = false
}

resource "google_compute_network" "this" {
  name                    = "${var.name}-net"
  auto_create_subnetworks = false

  depends_on = [google_project_service.apis]
}

resource "google_compute_subnetwork" "this" {
  name          = "${var.name}-subnet"
  network       = google_compute_network.this.id
  ip_cidr_range = "10.10.0.0/24"
}

resource "google_compute_firewall" "ssh_iap" {
  name      = "${var.name}-ssh-iap"
  network   = google_compute_network.this.name
  direction = "INGRESS"
  # Address range used by IAP TCP forwarding.
  source_ranges = ["35.235.240.0/20"]
  target_tags   = [var.name]

  allow {
    protocol = "tcp"
    ports    = ["22"]
  }
}

resource "google_compute_instance" "this" {
  name         = var.name
  machine_type = "e2-micro"
  tags         = [var.name]

  boot_disk {
    initialize_params {
      image = "debian-cloud/debian-13"
      size  = 30
      type  = "pd-standard" # the only disk type in the Free Tier
    }
  }

  network_interface {
    subnetwork = google_compute_subnetwork.this.id

    # Temporary public address, needed to reach the internet (outbound).
    # It may be charged: check the pricing page.
    access_config {}
  }

  metadata = {
    enable-oslogin = "TRUE"
    startup-script = file("${path.module}/startup.sh")
  }

  # No service account block: the VM gets no access to Google Cloud APIs.

  shielded_instance_config {
    enable_secure_boot          = true
    enable_vtpm                 = true
    enable_integrity_monitoring = true
  }

  allow_stopping_for_update = true
}
