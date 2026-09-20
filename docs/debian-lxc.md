# Debian and LXC installation

The application supports Debian 12 or newer with Python 3.11 or newer. An LXC container uses the
same native installation; Proxmox is not required by the application.

Recommended filesystem layout:

```text
/opt/artist-photo-manager/venv       application virtual environment
/var/lib/artist-photo-manager        persistent application data
/music                               bind-mounted music library
```

Run the service as a dedicated unprivileged user. That user needs execute/read permission on the
library and write permission in every artist folder where `artist.jpg` may be created. For an LXC
bind mount, UID/GID mapping and host ACLs must be configured by the container administrator before
the web setup can pass its write test.

Example service command:

```text
/opt/artist-photo-manager/venv/bin/artist-photo-manager
```

Set `APM_DATA_DIR=/var/lib/artist-photo-manager`. The first boot prints the setup token to the
system journal. Retrieve it with:

```text
systemctl status artist-photo-manager --no-pager --full
```

The service provides HTTP only. TLS and reverse proxies are optional infrastructure concerns and
are not required for local operation.

