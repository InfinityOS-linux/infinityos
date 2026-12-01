/*
 * InfinityOS Curated Linux Rootkit & Stealth Persistence Signatures
 * License: GPL-3.0-or-later
 */

rule Linux_Rootkit_Diamorphine
{
    meta:
        description = "Detects Diamorphine LKM Linux rootkit indicators"
        category = "rootkit"
        severity = "critical"
    strings:
        $s1 = "diamorphine_init" ascii
        $s2 = "diamorphine_cleanup" ascii
        $s3 = "give_root" ascii
        $s4 = "module_hide" ascii
        $s5 = "hacked_getdents" ascii
    condition:
        uint32(0) == 0x464c457f and filesize < 10MB and 3 of ($s*)
}

rule Linux_Rootkit_Reptile
{
    meta:
        description = "Detects Reptile LKM/userland Linux rootkit"
        category = "rootkit"
        severity = "critical"
    strings:
        $s1 = "/reptile/reptile" ascii
        $s2 = "reptile_cmd" ascii
        $s3 = "hide_proc_from_user" ascii
        $s4 = "khook_init" ascii
        $s5 = "KHOOK_" ascii
    condition:
        uint32(0) == 0x464c457f and filesize < 10MB and 3 of ($s*)
}

rule Linux_Rootkit_Symbiote_BPF
{
    meta:
        description = "Detects Symbiote shared-object LD_PRELOAD Linux rootkit"
        category = "rootkit"
        severity = "critical"
    strings:
        $s1 = "symbiote" ascii nocase
        $s2 = "hook_fopen" ascii
        $s3 = "hidden_ports" ascii
        $s4 = "/proc/net/tcp" ascii
        $s5 = "libc.so.6" ascii
        $s6 = "dlsym" ascii
    condition:
        uint32(0) == 0x464c457f and filesize < 5MB and ($s5 and $s6) and 3 of ($s1, $s2, $s3, $s4)
}

rule Linux_Rootkit_Orbit_LDPreload
{
    meta:
        description = "Detects Orbit user-space LD_PRELOAD Linux rootkit"
        category = "rootkit"
        severity = "critical"
    strings:
        $s1 = "/dev/shm/.orbit" ascii
        $s2 = "ORBIT_HIDE" ascii
        $s3 = "/etc/ld.so.preload" ascii
        $s4 = "pam_authenticate" ascii
        $s5 = "readdir64" ascii
    condition:
        uint32(0) == 0x464c457f and filesize < 5MB and 3 of ($s*)
}

rule Linux_Rootkit_HiddenWasp
{
    meta:
        description = "Detects HiddenWasp Linux trojan and userland rootkit"
        category = "rootkit"
        severity = "critical"
    strings:
        $s1 = "/lib/libseLinux.so" ascii
        $s2 = "sftp-server" ascii
        $s3 = "/proc/%d/maps" ascii
        $s4 = "ld.so.preload" ascii
        $s5 = "_init_wasp" ascii
    condition:
        uint32(0) == 0x464c457f and filesize < 10MB and 3 of ($s*)
}

rule Linux_Rootkit_Skidmap
{
    meta:
        description = "Detects Skidmap kernel-mode cryptomining rootkit"
        category = "rootkit"
        severity = "critical"
    strings:
        $s1 = "iproute_skid" ascii
        $s2 = "/lib/modules/%s/kernel/net" ascii
        $s3 = "kauditd_printk_skb" ascii
        $s4 = "cpu_info_override" ascii
        $s5 = "pam_unix.so" ascii
    condition:
        uint32(0) == 0x464c457f and filesize < 15MB and 3 of ($s*)
}

rule Linux_Rootkit_Jynx_Azazel_Beurk
{
    meta:
        description = "Detects Jynx2, Azazel, or Beurk LD_PRELOAD userland rootkits"
        category = "rootkit"
        severity = "high"
    strings:
        $a1 = "MAGIC_STRING" ascii
        $a2 = "HIDE_THIS_SHELL" ascii
        $a3 = "CLEANED_LD_PRELOAD" ascii
        $b1 = "__beurk_" ascii
        $b2 = "accept_backdoor" ascii
        $c1 = "azazel_init" ascii
        $c2 = "pam_sm_authenticate" ascii
        $dlsym = "RTLD_NEXT" ascii
    condition:
        uint32(0) == 0x464c457f and filesize < 5MB and
        (2 of ($a*) or 2 of ($b*) or (all of ($c*) and $dlsym))
}
