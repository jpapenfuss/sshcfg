# A client with far too many hosts and keys, to see where sshcfg gets slow. From the top folder:
#   python3 build.py
#   docker build -t sshcfg-scale -f tests/scale/Dockerfile .
#   docker run --rm -it sshcfg-scale                                  to look around
#   docker run --rm sshcfg-scale python3 -B tests/scale/measure.py    to time it
# A config made of 2,000 small files of every kind instead:
#   docker run --rm -it sshcfg-scale sh -c "rm -r ~/.ssh && python3 -B tests/scale/make_files.py ~ 2000 && ./sshcfg"
# The keys get made in here and are in no other place. More of them: --build-arg KEYS=50000
FROM python:3-slim
RUN apt-get update -q && apt-get install -qy --no-install-recommends openssh-client && rm -rf /var/lib/apt/lists/* \
    && useradd -m me
USER me
WORKDIR /src
COPY tests/scale/make_home.py /tmp/
ARG HOSTS=20000 KEYS=10000
RUN python3 -B /tmp/make_home.py /home/me $HOSTS $KEYS
COPY sshcfg ./
COPY tests/helpers.py tests/
COPY tests/bin tests/bin
COPY tests/scale/measure.py tests/scale/make_files.py tests/scale/
ENV LANG=C.UTF-8 TERM=xterm-256color
CMD ["./sshcfg"]
