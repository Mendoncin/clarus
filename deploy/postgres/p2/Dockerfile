FROM docker.io/library/postgres:18.7-bookworm@sha256:e742a2668255221388004f3a42b6150a2103f5054ab3a4a93ae9e4f01e551c35 AS postgres

FROM postgres AS build
ENV LC_ALL=C.UTF-8 \
    SOURCE_DATE_EPOCH=1796774400

# PGXS and the server headers must match the PostgreSQL package in the base.
ADD --checksum=sha256:4e33527570842e3b979edb9984c3de249dca28c7d9c4c8daa4916524e76db841 \
    https://apt-archive.postgresql.org/pub/repos/apt/pool/main/p/postgresql-18/postgresql-server-dev-18_18.7-1.pgdg12+5_amd64.deb /tmp/pg-dev.deb
ADD --checksum=sha256:d076a3098010905fd60256649327809651f6288327db6413f0938305f62ea299 \
    https://codeload.github.com/pgvector/pgvector/tar.gz/8ee86c96f0fd72390f890aa8a336fda6d3ab4c6c /tmp/pgvector.tar.gz
ADD --checksum=sha256:0d5f444f594e48c1e16a41d8fc628a09b24c658916a1274025c2330f2a802bed \
    https://snapshot.debian.org/archive/debian/20261209T000000Z/pool/main/c/ca-certificates/ca-certificates_20230311+deb12u1_all.deb /tmp/p2-ca.deb

RUN test "$(dpkg --print-architecture)" = amd64 \
    && test "$(postgres --version | cut -d ' ' -f 3)" = 18.7 \
    && dpkg-deb -x /tmp/p2-ca.deb /tmp/p2-ca \
    && cat /tmp/p2-ca/usr/share/ca-certificates/mozilla/*.crt > /tmp/p2-ca.pem \
    && printf '%s\n' 'deb [check-valid-until=no signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] https://snapshot.debian.org/archive/debian/20261209T000000Z/ bookworm main' > /tmp/p2.list \
    && printf '%s\n' 'Dir::Etc::sourcelist "/tmp/p2.list";' 'Dir::Etc::sourceparts "-";' \
        'Acquire::https::CaInfo "/tmp/p2-ca.pem";' 'Acquire::Retries "3";' > /tmp/p2-apt.conf \
    && apt-get -c /tmp/p2-apt.conf -o APT::Update::Error-Mode=any update \
    && apt-get -c /tmp/p2-apt.conf install -y --no-install-recommends gcc libc6-dev make \
    && dpkg-deb -x /tmp/pg-dev.deb / \
    && mkdir /tmp/pgvector \
    && tar -xzf /tmp/pgvector.tar.gz --strip-components=1 -C /tmp/pgvector \
    && make -C /tmp/pgvector OPTFLAGS="" with_llvm=no \
    && make -C /tmp/pgvector OPTFLAGS="" with_llvm=no DESTDIR=/install install \
    && grep -Fx "default_version = '0.8.6'" /install/usr/share/postgresql/18/extension/vector.control \
    && install -Dm644 /tmp/pgvector/LICENSE /install/usr/share/doc/pgvector/LICENSE

FROM postgres
LABEL org.opencontainers.image.title="Clarus BK-024 P2 PostgreSQL reference" \
      org.opencontainers.image.version="18.7-pgvector-0.8.6" \
      org.opencontainers.image.source="https://github.com/pgvector/pgvector" \
      org.opencontainers.image.revision="8ee86c96f0fd72390f890aa8a336fda6d3ab4c6c" \
      org.opencontainers.image.base.name="docker.io/library/postgres:18.7-bookworm" \
      org.opencontainers.image.base.digest="sha256:e7213419f07ddec4185ba84d357ab644cf19c52e7ef95ac59ff37cb6c8e1c763"
COPY --from=build /install/ /
