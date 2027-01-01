%global debug_package %{nil}
%global commit a19998fe4f10083b4db4fd4feaf97a17943e5058
%global legacy fbf986d5a8da99b25e351c448502ca6926e9b5a8
Name:           infinityos-droidloom-presenter
Version:        0.1.0
Release:        75.%{?infinity_release}%{!?infinity_release:1}%{?dist}
Summary:        Droidloom 75 window presentation for NVIDIA on InfinityOS
License:        GPL-3.0-or-later
URL:            https://github.com/denialwm/droidloom
Vendor:         InfinityOS
Source0:        droidloom-%{commit}.tar.gz
Source1:        infinityos-droidloom-generator
Source2:        droidloom-%{legacy}.tar.gz
Source3:        nvidia-gnome-66.patch
Patch0:         nvidia-gnome.patch
BuildRequires:  cargo rust gcc pkgconf-pkg-config mesa-libgbm-devel libxkbcommon-devel wayland-devel
Requires:       bash coreutils sed

%description
Prefer compatible GPU layouts on the same NVIDIA device when Mutter
cannot import linear buffers. Only the matching Droidloom presenter is
selected. The upstream Android image and runtime stay independently updatable.

%prep
%autosetup -n droidloom-%{commit} -p1

mkdir legacy
tar -xzf %{SOURCE2} --strip-components=1 -C legacy
patch --directory legacy --fuzz=0 -p1 < %{SOURCE3}

%build
(cd legacy && cargo build --locked --release -p droidloom-wayland)
cargo build --locked --release -p droidloom-wayland

%install
install -Dm755 legacy/target/release/droidloom-wayland %{buildroot}/usr/libexec/infinityos/droidloom-wayland-66
install -Dm755 target/release/droidloom-wayland %{buildroot}/usr/libexec/infinityos/droidloom-wayland
install -Dm755 %{SOURCE1} %{buildroot}/usr/lib/systemd/user-generators/infinityos-droidloom
mkdir -p %{buildroot}/usr/share/infinityos/build-revisions
echo '%{infinity_revision}' > %{buildroot}/usr/share/infinityos/build-revisions/%{name}

%files
%license LICENSE LICENSES THIRD_PARTY.md
/usr/libexec/infinityos/droidloom-wayland-66
/usr/libexec/infinityos/droidloom-wayland
/usr/lib/systemd/user-generators/infinityos-droidloom
/usr/share/infinityos/build-revisions/%{name}
