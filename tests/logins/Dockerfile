# Real logins, by password and by key and through a jump host, with everything in one container. From the top folder:
#   python3 build.py
#   docker build -t sshcfg-logins -f tests/logins/Dockerfile .
#   docker run --rm --network none sshcfg-logins
FROM ubuntu:24.04
# the password is only for in here
RUN apt-get update -q && apt-get install -qy --no-install-recommends python3 openssh-client openssh-server sudo >/dev/null \
    && rm -rf /var/lib/apt/lists/* && mkdir -p /run/sshd && useradd -m -s /bin/bash me && useradd -m -s /bin/bash deploy \
    && echo "deploy:sesame" | chpasswd && echo "me ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/me && echo "PS1='$ '" >> /home/deploy/.bashrc
WORKDIR /src
COPY sshcfg ./
COPY tests/helpers.py tests/
COPY tests/logins/logins.py tests/logins/
ENV LANG=C.UTF-8 TERM=xterm-256color
# the second one is the way behind the jump host, and only takes keys
CMD /usr/sbin/sshd -p 2222 -o ListenAddress=127.0.0.1 \
    && /usr/sbin/sshd -p 2223 -o ListenAddress=127.0.0.2 -o PasswordAuthentication=no \
    && exec sudo -u me -H --preserve-env=LANG,TERM python3 -B tests/logins/logins.py
