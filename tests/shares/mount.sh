# Starts a server, mounts its share and runs shares.py on it. Only for the container, see Dockerfile.
[ -e /.dockerenv ] || exit 1
kind=${1:?nfs, squash or smb}
grep -q "$HOSTNAME" /etc/hosts || echo "127.0.0.1 $HOSTNAME" >> /etc/hosts  # or sudo complains
mkdir -p /srv/share/s /mnt/smb /mnt/nfs /run/ganesha /run/dbus /run/samba

if [ "$kind" = smb ]; then
    chown me:me /srv/share/s
    printf '[global]\nserver min protocol = SMB3\n[s]\npath = /srv/share/s\nread only = no\n' > /etc/samba/smb.conf
    printf 'pw\npw\n' | smbpasswd -s -a me > /dev/null
    smbd -D
    try="mount -t cifs //127.0.0.1/s /mnt/smb -o user=me,password=pw,uid=me,gid=me,file_mode=0600,dir_mode=0700"
else
    squash=No_Root_Squash owner=me
    [ "$kind" = squash ] && squash="All_Squash; Anonymous_Uid = 4242; Anonymous_Gid = 4242" owner=4242
    chown "$owner" /srv/share/s
    cat > /tmp/ganesha.conf <<END
NFS_CORE_PARAM { Protocols = 4; Enable_NLM = false; }
NFSV4 { Graceless = true; }
EXPORT { Export_Id = 1; Path = /srv/share/s; Pseudo = /s; Access_Type = RW; SecType = sys; Squash = $squash; FSAL { Name = VFS; } }
END
    rpcbind
    dbus-daemon --system --fork
    ganesha.nfsd -f /tmp/ganesha.conf -L /tmp/ganesha.log
    try="mount -t nfs4 127.0.0.1:/s /mnt/nfs -o vers=4.1"
fi

for _ in $(seq 40); do
    sleep 0.5
    $try 2> /tmp/why && break
done
mountpoint -q /mnt/smb || mountpoint -q /mnt/nfs || { cat /tmp/why; exit 1; }
sudo -u me -H --preserve-env=LANG,TERM python3 -B tests/shares/shares.py "$kind"
status=$?
umount -l /mnt/smb /mnt/nfs 2> /dev/null
exit $status
