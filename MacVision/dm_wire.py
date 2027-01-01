"""Single outstanding encrypted request, no camera data in HUD packets."""
import os
import struct
import time

SIZE = 2*352*256*3
RESULT = struct.Struct('!fff')
NETWORKS = ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')


def local(ip):
  import ipaddress
  return isinstance(ip, str) and any(ipaddress.IPv4Address(ip) in ipaddress.ip_network(n) for n in NETWORKS)


def seal(key, label, raw):
  nonce = os.urandom(12)
  try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
  except ImportError:
    from Crypto.Cipher import AES
    c = AES.new(key, AES.MODE_GCM, nonce=nonce)
    c.update(label)
    data, tag = c.encrypt_and_digest(raw)
    return nonce + data + tag
  return nonce + AESGCM(key).encrypt(nonce, raw, label)


def receive(sock, key, label, size, deadline):
  data = bytearray()
  while len(data) < size+28:
    remaining = deadline-time.monotonic()
    if remaining <= 0:
      raise TimeoutError()
    sock.settimeout(remaining)
    chunk = sock.recv(size+28-len(data))
    if not chunk:
      raise ConnectionError()
    data.extend(chunk)
  b = bytes(data)
  try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
  except ImportError:
    from Crypto.Cipher import AES
    c = AES.new(key, AES.MODE_GCM, nonce=b[:12])
    c.update(label)
    return c.decrypt_and_verify(b[12:-16], b[-16:])
  return AESGCM(key).decrypt(b[:12], b[12:], label)
