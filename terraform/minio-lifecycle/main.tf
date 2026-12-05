# Lifecycle (ILM) rules for versioned buckets.
#
# Site replication needs versioning on every bucket. Without a rule, each delete keeps the
# old version and adds a delete marker, so space never comes back. On 2026-12-05 minio-1 used
# 743 GiB for 147 GiB of current Thanos data (63,290 versions, 21,830 delete markers).
#
# Silo drops AbortIncompleteMultipartUpload rules. It cleans stale multipart uploads itself
# after 24 h (api stale_uploads_expiry=24h), so no rule is needed for that.
#
# Buckets not listed here keep their full version history on purpose (tfstate, obsidian,
# firmware, homelab).

locals {
  # bucket => days an old (noncurrent) version is kept
  noncurrent_days = {
    # Thanos never reads old versions. Its compactor deletes blocks it replaced.
    thanos = "1d"
    # Build cache of the CraftAudible runner. Old versions have no value.
    mbx-craftaudible = "1d"
  }
}

resource "minio_ilm_policy" "noncurrent" {
  for_each = local.noncurrent_days

  bucket = each.key

  rule {
    id     = "expire-noncurrent-versions"
    status = "Enabled"

    noncurrent_expiration {
      days = each.value
    }
  }

  rule {
    id                           = "remove-expired-delete-markers"
    status                       = "Enabled"
    expired_object_delete_marker = true
  }
}

# Same rules on minio-2. Site replication does not copy them.
resource "minio_ilm_policy" "noncurrent_m2" {
  provider = minio.m2
  for_each = local.noncurrent_days

  bucket = each.key

  rule {
    id     = "expire-noncurrent-versions"
    status = "Enabled"

    noncurrent_expiration {
      days = each.value
    }
  }

  rule {
    id                           = "remove-expired-delete-markers"
    status                       = "Enabled"
    expired_object_delete_marker = true
  }
}
