#!/bin/bash
# bwrap-tex.sh
set -eu

echo "bubblewrapping call $*" >&2

tmpdir=`mktemp -d`
trap 'rm -rf -- "$tmpdir"' EXIT

# for TeX Live, bin only the libraries and TeX Live (luatex, xetex etc need a lot of libs)
RO_BIND_TEXLIVE="\
    --ro-bind /lib/x86_64-linux-gnu/ /lib/x86_64-linux-gnu/ \
    --ro-bind /usr/local/texlive/ /usr/local/texlive/ \
"

# for all other program, that is ps2pdf at the moment, we bind the libs as well
# as necessary directories for ghostscript
RO_BIND_BIN="\
    --ro-bind /lib/x86_64-linux-gnu/ /lib/x86_64-linux-gnu/ \
    --ro-bind /usr/share/ghostscript/ /usr/share/ghostscript/ \
    --ro-bind /var/lib/ghostscript/ /var/lib/ghostscript/ \
    --ro-bind /usr/share/color/icc/ghostscript/ /usr/share/color/icc/ghostscript/ \
    --ro-bind /usr/share/fonts/ /usr/share/fonts/ \
    --ro-bind /etc/paperspecs /etc/paperspecs \
    --ro-bind /etc/fonts/ /etc/fonts/ \
"

# ro-bind each of these that exists
ro_bind_existing() {
    for d in "$@"; do
        if [ -e "$d" ]; then printf -- '--ro-bind %s %s ' "$d" "$d"; fi
    done
}

# defaults for TeX and /usr/bin programs; the latexml_oxide profile changes them
AS_PID1="--as-pid-1"
PRE_BIND="--dev-bind /dev/null /dev/null"
WORK_BIND="--bind . /home/nobody/work/ --chdir /home/nobody/work/"
EXTRA_ENV=""

CMD="$1"
FULLPATH_CMD=$(type -p "$CMD")
case "$FULLPATH_CMD" in
  ## latexml_oxide (format=html): the TeX tree read-only and the graphics tools it calls
  ## (ImageMagick, linked through /etc/alternatives, gs, mutool, pdftocairo); the binary is
  ## bound and run by its full path. The kpsewhich first on PATH picks the tree, backend and
  ## format dump, so TeX Live's bin dir comes first (a distro kpsewhich is 10-35x slower).
  ## Not PID 1: bwrap's own PID 1 reaps the processes it starts (0.8.0's image converters
  ## also refused a PID-1 parent; 0.8.1's do not). /proc is for the --max-memory
  ## watchdog, which reads its RSS there. Only in/ and out/ are bound, not the request dir
  ## with the upload and the console file.
  */latexml_oxide)
    KPSEWHICH=$(type -p kpsewhich)
    TLBIN=$(dirname "$KPSEWHICH")
    RO_BIND="$RO_BIND_BIN $(ro_bind_existing /usr/local/texlive /usr/lib/x86_64-linux-gnu /etc/ImageMagick-6 \
        /etc/ImageMagick-7 /usr/share/ImageMagick-6 /usr/share/ImageMagick-7 /usr/share/poppler /usr/share/fontconfig \
        /usr/local/share/latexml-oxide /etc/alternatives) \
        --ro-bind $FULLPATH_CMD $FULLPATH_CMD"
    AS_PID1=""
    PRE_BIND="--dev /dev --proc /proc"
    WORK_BIND="--bind . /home/nobody/work/in --bind ../out /home/nobody/work/out --chdir /home/nobody/work/in"
    EXTRA_ENV="--setenv PATH $TLBIN:/bin"
    shift
    set -- "$FULLPATH_CMD" "$@"
    ;;
  /usr/bin/*) RO_BIND="$RO_BIND_BIN" ;;
  ## for xelatex we need gs setup, too
  */xelatex) RO_BIND="$RO_BIND_BIN $RO_BIND_TEXLIVE" ;;
  /usr/local/texlive/*) RO_BIND="$RO_BIND_TEXLIVE" ;;
  *) echo "Unknown location of binary: $FULLPATH_CMD for call $*, exiting." >&2; exit 1 ;;
esac

# comments on the bwrap call:
# - we don't need (and don't want) --clearenv, since the Python code already prepares the env
#   and we need to pass some values (FORCE_SOURCE_DATE etc) forward
# - stock bwrap (Debian's package, from arxiv-texlive-base): its loopback setup for
#   --unshare-net (via --unshare-all) fails on gVisor, so the services run on Cloud Run gen2
# - --die-with-parent is what makes a timed-out run actually die: on timeout the
#   Python side kills this shell, and without it bwrap keeps running with the TeX
#   process inside, holding the stdout/stderr pipes open. --new-session puts the
#   sandbox in its own session, so killing the process group does not reach it
#   either.
# - we need /dev/null for ps2pdf/gs, biber and shell redirects; --dev-bind, not --bind:
#   --bind mounts it nodev, and a real kernel (Cloud Run gen2) then refuses to open it
#   ("Permission denied"; gVisor/gen1 ignored nodev)
# - it would be nice to use --overlay-src/--overlay as in
#     --overlay-src /usr/local/texlive/2023/texmf-var/ --tmp-overlay /usr/local/texlive/2023/texmf-var/
#   but it fails on gvisor
bwrap \
    --unshare-all \
    --new-session \
    $AS_PID1 \
    --die-with-parent \
    --uid 65534 --gid 65534 \
    --cap-drop ALL \
    --bind $tmpdir /tmp \
    --ro-bind /etc/profile /etc/profile \
    --ro-bind /bin/ /bin/ \
    --ro-bind /usr/bin/ /usr/bin/ \
    --ro-bind /lib64/ld-linux-x86-64.so.2 /lib64/ld-linux-x86-64.so.2 \
    --ro-bind /usr/lib/locale/ /usr/lib/locale/ \
    $RO_BIND \
    $PRE_BIND \
    --setenv PATH /bin \
    --setenv TEXMFVAR /home/nobody/work/texmf-var \
    $EXTRA_ENV \
    $WORK_BIND \
    "$@"

