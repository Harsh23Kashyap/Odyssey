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
    execve(EXPORTER_PATH, argv, environ);
    return fail("GRANULAR_LAUNCHER_FAILED exporter execve\n");
}
#else
#include <assert.h>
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
    return 0;
}
#endif
