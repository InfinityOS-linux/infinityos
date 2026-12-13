%global debug_package %{nil}
%global commit fbf986d5a8da99b25e351c448502ca6926e9b5a8
Name:           infinityos-droidloom-presenter
Version:        0.1.0
Release:        66.%{?infinity_release}%{!?infinity_release:1}%{?dist}
Summary:        Droidloom 66 window presentation for NVIDIA on InfinityOS
License:        GPL-3.0-or-later
URL:            https://github.com/denialwm/droidloom
Vendor:         InfinityOS
Source0:        droidloom-%{commit}.tar.gz
Source1:        infinityos-droidloom-generator
Patch0:         nvidia-gnome.patch
BuildRequires:  cargo rust gcc pkgconf-pkg-config mesa-libgbm-devel libxkbcommon-devel wayland-devel
Requires:       bash coreutils sed

%description
Prefer compatible GPU layouts on the same NVIDIA device when Mutter
cannot import linear buffers. Only the matching Droidloom presenter is
selected. The upstream Android image and runtime stay independently updatable.

%prep
%autosetup -n droidloom-%{commit} -p1

%build
cargo build --locked --release -p droidloom-wayland

%install
install -Dm755 target/release/droidloom-wayland %{buildroot}/usr/libexec/infinityos/droidloom-wayland
install -Dm755 %{SOURCE1} %{buildroot}/usr/lib/systemd/user-generators/infinityos-droidloom
mkdir -p %{buildroot}/usr/share/infinityos/build-revisions
echo '%{infinity_revision}' > %{buildroot}/usr/share/infinityos/build-revisions/%{name}

%files
%license LICENSE LICENSES THIRD_PARTY.md
/usr/libexec/infinityos/droidloom-wayland
/usr/lib/systemd/user-generators/infinityos-droidloom
/usr/share/infinityos/build-revisions/%{name}
