#!/bin/sh
# Generate the test CA, the store server certificate and the client certificates into /certs (a stack volume).
set -eu
cd /certs
[ ! -f ready ] || exit 0
ca() { openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj "/CN=$2" -keyout "$1.key" -out "$1.pem" 2>/dev/null; }
leaf() { # name, CA, CN, extensions
    openssl req -newkey rsa:2048 -nodes -subj "/CN=$3" -keyout "$1.key" -out "$1.csr" 2>/dev/null
    printf '%s\n' "$4" > "$1.ext"
    openssl x509 -req -days 30 -in "$1.csr" -CA "$2.pem" -CAkey "$2.key" -CAcreateserial -extfile "$1.ext" -out "$1.pem" 2>/dev/null
}
ca ca stolon-func-ca
ca other-ca stolon-func-other-ca
leaf server ca store 'subjectAltName=DNS:etcdtls,DNS:consultls,DNS:server.dc1.consul,DNS:localhost
extendedKeyUsage=serverAuth,clientAuth'
leaf client ca client 'extendedKeyUsage=clientAuth'
leaf other-client other-ca client 'extendedKeyUsage=clientAuth'
chmod 644 ./*.key ./*.pem
touch ready
