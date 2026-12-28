"""Issue a short-lived local test certificate. The issuer key stays in memory."""
import ipaddress
import os
import pathlib
import subprocess
import sys
import tempfile

host = ipaddress.IPv4Address(sys.argv[1])
if not host.is_private or host.is_loopback:
    raise SystemExit("Use the Mac's private Wi-Fi address")
os.umask(0o077)
folder = pathlib.Path(tempfile.mkdtemp(prefix='rezilla-https-'))
os.chdir(folder)
pathlib.Path('share').mkdir()

def openssl(*args, data=None):
    return subprocess.check_output(['openssl', *args], input=data)

issuer = openssl('genpkey','-algorithm','EC','-pkeyopt','ec_paramgen_curve:prime256v1')
openssl('req','-new','-x509','-key','/dev/stdin','-sha256','-days','31',
        '-subj','/CN=Rezilla local test '+folder.name[-8:],
        '-addext','basicConstraints=critical,CA:TRUE,pathlen:0',
        '-addext','keyUsage=critical,keyCertSign,cRLSign',
        '-out','issuer.pem',data=issuer)
openssl('x509','-in','issuer.pem','-outform','DER','-out','share/Rezilla.cer')
openssl('req','-new','-newkey','ec','-pkeyopt','ec_paramgen_curve:prime256v1',
        '-nodes','-keyout','server.key','-out','server.csr','-subj','/CN='+str(host))
pathlib.Path('extensions').write_text(f"""basicConstraints=critical,CA:FALSE
subjectAltName=IP:{host}
keyUsage=critical,digitalSignature
extendedKeyUsage=serverAuth
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid
""")
openssl('x509','-req','-in','server.csr','-CA','issuer.pem','-CAkey','/dev/stdin',
        '-days','30','-sha256','-extfile','extensions','-out','server.pem',data=issuer)
del issuer
openssl('verify','-verify_ip',str(host),'-purpose','sslserver','-CAfile','issuer.pem','server.pem')
print(folder)
