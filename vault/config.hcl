# For one machine only: the port is not encrypted, so compose.yaml opens it to 127.0.0.1 alone.
listener "tcp" {
  address     = "0.0.0.0:8200"
  tls_disable = true
}

storage "raft" {
  path    = "/openbao/file"
  node_id = "vault"
}

api_addr      = "http://127.0.0.1:8200"
cluster_addr  = "http://127.0.0.1:8201"
max_lease_ttl = "87600h"

# Losing this key makes every record unreadable.
seal "static" {
  current_key_id = "1"
  current_key    = "env://RECOURSE_UNSEAL_KEY"
}

# Runs once, on the first start. The root token is thrown away afterwards.
initialize "recourse" {
  request "transit" {
    operation = "update"
    path      = "sys/mounts/transit"
    data      = { type = "transit" }
  }

  request "people-key" {
    operation = "update"
    path      = "transit/keys/people"
    data      = { type = "aes256-gcm96" }
  }

  request "log-key" {
    operation = "update"
    path      = "transit/keys/log"
    data      = { type = "ed25519" }
  }

  request "operator-policy" {
    operation = "update"
    path      = "sys/policies/acl/operator"
    data = {
      policy = <<-EOT
        path "transit/datakey/plaintext/people" { capabilities = ["update"] }
        path "transit/decrypt/people"           { capabilities = ["update"] }
        path "transit/keys/case-*"              { capabilities = ["create", "update"] }
        path "transit/encrypt/case-*"           { capabilities = ["update"] }
        path "transit/sign/log"                 { capabilities = ["update"] }
        path "transit/keys/log"                 { capabilities = ["read"] }
      EOT
    }
  }

  # A worker can unlock people in an open case, and end that access. It cannot use the people key.
  request "worker-policy" {
    operation = "update"
    path      = "sys/policies/acl/worker"
    data = {
      policy = <<-EOT
        path "transit/decrypt/case-*" { capabilities = ["update"] }
        path "transit/keys/case-*"    { capabilities = ["delete"] }
      EOT
    }
  }

  request "operator-token" {
    operation = "update"
    path      = "auth/token/create"
    data = {
      id = {
        eval_type       = "string"
        eval_source     = "env"
        env_var         = "RECOURSE_OPERATOR_TOKEN"
        require_present = true
      }
      policies  = ["operator"]
      no_parent = true
      ttl       = "87600h"
    }
  }

  request "worker-token" {
    operation = "update"
    path      = "auth/token/create"
    data = {
      id = {
        eval_type       = "string"
        eval_source     = "env"
        env_var         = "RECOURSE_WORKER_TOKEN"
        require_present = true
      }
      policies  = ["worker"]
      no_parent = true
      ttl       = "87600h"
    }
  }
}
