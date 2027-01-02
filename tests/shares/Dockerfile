# A config on real network shares, with the servers in the same container. From the top folder, on a Linux machine:
#   python3 build.py
#   docker build -t sshcfg-shares -f tests/shares/Dockerfile .
#   docker run --rm --privileged --network none sshcfg-shares nfs       or squash, or smb
# Two machines on one share, each in a container of its own: see two.py.
# It has to be privileged to mount them, and the kernel needs its modules for NFS and SMB.
FROM ubuntu:24.04
# the password is only for in here
RUN apt-get update -q && apt-get install -qy --no-install-recommends python3 openssh-client samba cifs-utils nfs-common \
        nfs-ganesha nfs-ganesha-vfs rpcbind dbus procps sudo >/dev/null \
    && rm -rf /var/lib/apt/lists/* && useradd -m -s /bin/bash me && echo "me ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/me
WORKDIR /src
COPY sshcfg ./
COPY tests/helpers.py tests/
COPY tests/shares/shares.py tests/shares/machine.py tests/shares/mount.sh tests/shares/
ENV LANG=C.UTF-8 TERM=xterm-256color
# the server can't export the container's own layers
VOLUME /srv/share
ENTRYPOINT ["bash", "tests/shares/mount.sh"]
