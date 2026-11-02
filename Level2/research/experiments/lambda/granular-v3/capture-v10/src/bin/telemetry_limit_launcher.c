/* Static launcher: install the exporter ceiling before loading its Rust ELF.
 * All pre-limit project work uses fixed stack buffers and direct file APIs.
 * The standalone exporter also verifies its inherited limit in Rust main.
 */
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/resource.h>
#include <unistd.h>

#ifndef EXPORTER_PATH
#define EXPORTER_PATH "/opt/granular-telemetry/telemetry-extension"
#endif
#define LIMIT_BYTES (40ULL * 1024ULL * 1024ULL)
#define STATUS_CAP (16U * 1024U)

static int parse_vm_size_bytes(const char *text, size_t length, uint64_t *value) {
    const char prefix[] = "VmSize:";
    size_t start = 0;
    while (start < length) {
        size_t end = start;
        while (end < length && text[end] != '\n') end++;
        if (end - start >= sizeof(prefix) - 1 &&
            memcmp(text + start, prefix, sizeof(prefix) - 1) == 0) {
            size_t p = start + sizeof(prefix) - 1;
            while (p < end && (text[p] == ' ' || text[p] == '\t')) p++;
            uint64_t kib = 0;
            size_t digits = 0;
            while (p < end && text[p] >= '0' && text[p] <= '9') {
                unsigned digit = (unsigned)(text[p++] - '0');
                if (kib > (UINT64_MAX - digit) / 10) return 0;
                kib = kib * 10 + digit;
                digits++;
            }
            size_t separator = p;
            while (p < end && (text[p] == ' ' || text[p] == '\t')) p++;
            if (p == separator) return 0;
            if (!digits || end - p < 2 || text[p] != 'k' || text[p + 1] != 'B') return 0;
            p += 2;
            while (p < end && (text[p] == ' ' || text[p] == '\t')) p++;
            if (p != end || kib > UINT64_MAX / 1024) return 0;
            *value = kib * 1024;
            return 1;
        }
        start = end + 1;
    }
    return 0;
}

static int current_vm_size_bytes(uint64_t *value) {
    char text[STATUS_CAP + 1];
    int fd = open("/proc/self/status", O_RDONLY | O_CLOEXEC);
    if (fd < 0) return 0;
    size_t used = 0;
    while (used < sizeof(text)) {
        ssize_t count = read(fd, text + used, sizeof(text) - used);
        if (count == 0) break;
        if (count < 0) {
            if (errno == EINTR) continue;
            close(fd);
            return 0;
        }
        used += (size_t)count;
    }
    if (close(fd) != 0 || used > STATUS_CAP) return 0;
    return parse_vm_size_bytes(text, used, value);
}

static int choose_limits(struct rlimit inherited, uint64_t vm_bytes,
                         struct rlimit *selected) {
    rlim_t requested = (rlim_t)LIMIT_BYTES;
    selected->rlim_max = inherited.rlim_max < requested ? inherited.rlim_max : requested;
    selected->rlim_cur = inherited.rlim_cur < selected->rlim_max ? inherited.rlim_cur : selected->rlim_max;
    return selected->rlim_cur > vm_bytes;
}

static int fail(const char *message) {
    /* No allocation-dependent logger is required for a startup failure. */
    (void)write(STDERR_FILENO, message, strlen(message));
    return 126;
}

#define CHILD_ENV_MAX_ENTRIES 2048U
#define CHILD_ENV_REQUIRED_SETTINGS 2U
static char child_arena_setting[] = "MALLOC_ARENA_MAX=1";
static char child_glibc_tunables_setting[] = "GLIBC_TUNABLES=glibc.malloc.mmap_threshold=131072";
static int is_arena_setting(const char *entry) {
    static const char prefix[] = "MALLOC_ARENA_MAX=";
    return entry && strncmp(entry, prefix, sizeof(prefix) - 1) == 0;
}
static int is_glibc_tunables_setting(const char *entry) {
    static const char prefix[] = "GLIBC_TUNABLES=";
    return entry && strncmp(entry, prefix, sizeof(prefix) - 1) == 0;
}
static int is_legacy_mmap_threshold_setting(const char *entry) {
    static const char prefix[] = "MALLOC_MMAP_THRESHOLD_";
    return entry && strncmp(entry, prefix, sizeof(prefix) - 1) == 0;
}

/* Preserve every non-allocation environment entry without calling malloc/setenv.
 * The pointer array lives on the launcher stack and is copied by execve.
 * Replace GLIBC_TUNABLES as a whole so no inherited tunable can override the
 * controlled mmap threshold. Legacy MALLOC_MMAP_THRESHOLD_ entries are also
 * removed to prevent a second source of allocator-policy configuration.
 */
static int build_child_env(char *const input[], char *output[CHILD_ENV_MAX_ENTRIES + 1]) {
    if (!input || !output) return 0;
    size_t scanned = 0;
    size_t count = 0;
    while (input[scanned]) {
        if (scanned >= CHILD_ENV_MAX_ENTRIES) return 0;
        char *entry = input[scanned++];
        if (is_arena_setting(entry) || is_glibc_tunables_setting(entry) ||
            is_legacy_mmap_threshold_setting(entry)) continue;
        if (count >= CHILD_ENV_MAX_ENTRIES - CHILD_ENV_REQUIRED_SETTINGS) return 0;
        output[count++] = entry;
    }
    if (count > CHILD_ENV_MAX_ENTRIES - CHILD_ENV_REQUIRED_SETTINGS) return 0;
    output[count++] = child_glibc_tunables_setting;
    output[count++] = child_arena_setting;
    output[count] = NULL;
    return 1;
}

#ifndef LAUNCHER_UNIT_TEST
extern char **environ;
int main(int argc, char **argv) {
    struct rlimit inherited, selected, actual;
    uint64_t vm_bytes = 0;
    if (argc < 1 || !argv || !argv[0]) return fail("GRANULAR_LAUNCHER_FAILED arguments\n");
    if (getrlimit(RLIMIT_AS, &inherited) != 0 || !current_vm_size_bytes(&vm_bytes))
        return fail("GRANULAR_LAUNCHER_FAILED cannot inspect address-space boundary\n");
    if (!choose_limits(inherited, vm_bytes, &selected))
        return fail("GRANULAR_LAUNCHER_FAILED existing mappings do not fit inherited ceiling\n");
    if (setrlimit(RLIMIT_AS, &selected) != 0 || getrlimit(RLIMIT_AS, &actual) != 0 ||
        actual.rlim_cur != selected.rlim_cur || actual.rlim_max != selected.rlim_max)
        return fail("GRANULAR_LAUNCHER_FAILED limit installation/readback\n");
    fprintf(stderr, "GRANULAR_TELEMETRY_LAUNCHER_RLIMIT_AS requested_bytes=%llu effective_bytes=%llu hard_bytes=%llu vm_size_before_bytes=%llu\n",
            LIMIT_BYTES, (unsigned long long)actual.rlim_cur,
            (unsigned long long)actual.rlim_max, (unsigned long long)vm_bytes);
    char *child_env[CHILD_ENV_MAX_ENTRIES + 1];
    if (!build_child_env(environ, child_env))
        return fail("GRANULAR_LAUNCHER_FAILED child environment capacity\n");
    execve(EXPORTER_PATH, argv, child_env);
    return fail("GRANULAR_LAUNCHER_FAILED exporter execve\n");
}
#else
#include <assert.h>
static size_t count_prefix(char *const entries[], const char *prefix) {
    size_t count = 0;
    size_t length = strlen(prefix);
    for (size_t i = 0; entries[i]; i++)
        if (strncmp(entries[i], prefix, length) == 0) count++;
    return count;
}
int main(void) {
    uint64_t bytes = 0;
    const char *good = "Name:\tlauncher\nVmSize:\t123 kB\n";
    assert(parse_vm_size_bytes(good, strlen(good), &bytes) && bytes == 123 * 1024);
    const char *bad[] = {"Name: x\n", "VmSize: -1 kB\n", "VmSize: 4 MB\n",
                         "VmSize: 18446744073709551615 kB\n", "VmSize: 12 kB extra\n", "VmSize: 12kB\n"};
    for (size_t i = 0; i < sizeof(bad) / sizeof(bad[0]); i++)
        assert(!parse_vm_size_bytes(bad[i], strlen(bad[i]), &bytes));
    struct rlimit selected;
    struct rlimit inherited = {.rlim_cur = 24 * 1024 * 1024, .rlim_max = 28 * 1024 * 1024};
    assert(choose_limits(inherited, 1024, &selected));
    assert(selected.rlim_cur == inherited.rlim_cur && selected.rlim_max == inherited.rlim_max);
    inherited.rlim_cur = RLIM_INFINITY; inherited.rlim_max = RLIM_INFINITY;
    assert(choose_limits(inherited, 1024, &selected));
    assert(selected.rlim_cur == LIMIT_BYTES && selected.rlim_max == LIMIT_BYTES);
    assert(!choose_limits(inherited, LIMIT_BYTES, &selected));

    char *duplicates[] = {"A=one", "MALLOC_ARENA_MAX=7", "B=two",
                          "MALLOC_ARENA_MAX=9", "GLIBC_TUNABLES=glibc.malloc.mmap_threshold=4096",
                          "GLIBC_TUNABLES=glibc.malloc.mmap_threshold=65536:glibc.malloc.trim_threshold=5",
                          "MALLOC_MMAP_THRESHOLD_=4096", "MALLOC_MMAP_THRESHOLD_=65536", NULL};
    char *child[CHILD_ENV_MAX_ENTRIES + 1];
    assert(build_child_env(duplicates, child));
    assert(child[0] == duplicates[0] && child[1] == duplicates[2]);
    assert(child[2] == child_glibc_tunables_setting && child[3] == child_arena_setting && child[4] == NULL);
    assert(strcmp(child[2], "GLIBC_TUNABLES=glibc.malloc.mmap_threshold=131072") == 0);
    assert(strcmp(child[3], "MALLOC_ARENA_MAX=1") == 0);
    assert(count_prefix(child, "GLIBC_TUNABLES=") == 1);
    assert(count_prefix(child, "MALLOC_ARENA_MAX=") == 1);
    assert(count_prefix(child, "MALLOC_MMAP_THRESHOLD_") == 0);

    char *without_override[] = {"A=one", "LANG=C", NULL};
    assert(build_child_env(without_override, child));
    assert(child[0] == without_override[0] && child[1] == without_override[1]);
    assert(child[2] == child_glibc_tunables_setting && child[3] == child_arena_setting && child[4] == NULL);
    assert(count_prefix(child, "GLIBC_TUNABLES=") == 1);
    assert(count_prefix(child, "MALLOC_ARENA_MAX=") == 1);

    char *short_entries[] = {"", "A", "X=", NULL};
    assert(build_child_env(short_entries, child));
    assert(child[0] == short_entries[0] && child[1] == short_entries[1]);
    assert(child[2] == short_entries[2] && child[3] == child_glibc_tunables_setting);
    assert(child[4] == child_arena_setting && child[5] == NULL);

    char *max_fit[CHILD_ENV_MAX_ENTRIES];
    for (size_t i = 0; i < CHILD_ENV_MAX_ENTRIES - CHILD_ENV_REQUIRED_SETTINGS; i++) max_fit[i] = "X=1";
    max_fit[CHILD_ENV_MAX_ENTRIES - CHILD_ENV_REQUIRED_SETTINGS] = NULL;
    assert(build_child_env(max_fit, child));
    assert(child[CHILD_ENV_MAX_ENTRIES - 2] == child_glibc_tunables_setting);
    assert(child[CHILD_ENV_MAX_ENTRIES - 1] == child_arena_setting);
    assert(child[CHILD_ENV_MAX_ENTRIES] == NULL);

    char *too_many[CHILD_ENV_MAX_ENTRIES + 2];
    for (size_t i = 0; i < CHILD_ENV_MAX_ENTRIES - CHILD_ENV_REQUIRED_SETTINGS + 1; i++) too_many[i] = "X=1";
    too_many[CHILD_ENV_MAX_ENTRIES - CHILD_ENV_REQUIRED_SETTINGS + 1] = NULL;
    assert(!build_child_env(too_many, child));
    puts("LAUNCHER_CHILD_ENV_TEST_PASS duplicate_conflicts absent_short max_fit overflow exact_settings");
    return 0;
}
#endif
