/*
 * Standalone Linux C allocation-failure probe payload.
 *
 * Compile this source only on the approved Linux target, then place the
 * resulting payload at the launcher's existing hardcoded
 * /opt/granular-telemetry/telemetry-extension path for a bounded probe run.
 * Do not rebuild or replace telemetry_limit_launcher.c for this test.
 *
 * This measures this standalone probe payload under the launcher-installed
 * RLIMIT_AS. It is not evidence of the Rust telemetry helper's own pressure.
 * Both requests exceed the finite hard address-space cap and are never read
 * or written; a surprising successful mapping/allocation is released at once.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <unistd.h>

#define PROBE_LIMIT_BYTES ((uint64_t)40U * 1024U * 1024U)
#define PROBE_PAGE_BYTES ((size_t)4096U)
#define JSON_CAP ((size_t)1024U)

static int limit_is_within_cap(const struct rlimit *limit) {
    if (limit->rlim_cur == RLIM_INFINITY || limit->rlim_max == RLIM_INFINITY) return 0;
    return limit->rlim_cur <= limit->rlim_max &&
           (uint64_t)limit->rlim_cur <= PROBE_LIMIT_BYTES &&
           (uint64_t)limit->rlim_max <= PROBE_LIMIT_BYTES;
}

static int limits_unchanged(const struct rlimit *before, const struct rlimit *after) {
    return before->rlim_cur == after->rlim_cur && before->rlim_max == after->rlim_max;
}

static int write_all(int fd, const char *data, size_t length) {
    size_t written = 0;
    while (written < length) {
        ssize_t count = write(fd, data + written, length - written);
        if (count < 0) {
            if (errno == EINTR) continue;
            return 0;
        }
        if (count == 0) return 0;
        written += (size_t)count;
    }
    return 1;
}

int main(void) {
    struct rlimit before = {0, 0};
    struct rlimit after = {0, 0};
    const int before_ok = getrlimit(RLIMIT_AS, &before) == 0;
    const int cap_ok = before_ok && limit_is_within_cap(&before);
    size_t request_bytes = 0;
    int request_ok = 0;

    /* Valid runs request one page beyond the finite inherited hard cap. */
    if (cap_ok && (uint64_t)before.rlim_max <= (uint64_t)SIZE_MAX - PROBE_PAGE_BYTES) {
        request_bytes = (size_t)before.rlim_max + PROBE_PAGE_BYTES;
        request_ok = request_bytes > (size_t)before.rlim_max;
    }

    int malloc_errno = 0;
    int malloc_failed = 0;
    if (request_ok) {
        errno = 0;
        void *allocation = malloc(request_bytes);
        malloc_errno = errno;
        malloc_failed = allocation == NULL && malloc_errno == ENOMEM;
        if (allocation != NULL) free(allocation);
    }

    int mmap_errno = 0;
    int mmap_failed = 0;
    if (request_ok) {
        errno = 0;
        void *mapping = mmap(NULL, request_bytes, PROT_READ | PROT_WRITE,
                             MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        mmap_errno = errno;
        mmap_failed = mapping == MAP_FAILED && mmap_errno == ENOMEM;
        if (mapping != MAP_FAILED) (void)munmap(mapping, request_bytes);
    }

    const int after_ok = getrlimit(RLIMIT_AS, &after) == 0;
    const int caps_unchanged = before_ok && after_ok && limits_unchanged(&before, &after);
    const int pass = before_ok && cap_ok && request_ok && malloc_failed && mmap_failed &&
                     after_ok && caps_unchanged;
    char json[JSON_CAP];
    int length = snprintf(json, sizeof(json),
        "{\"component\":\"standalone_c_rlimit_probe_payload\","
        "\"probe_payload_is_helper_replacement\":true,\"helper_pressure_verified\":false,"
        "\"limit_bytes\":%llu,\"before_getrlimit_ok\":%s,\"effective_before_bytes\":%llu,"
        "\"hard_before_bytes\":%llu,\"cap_within_40_mib\":%s,\"request_bytes\":%llu,"
        "\"malloc_failed\":%s,\"malloc_errno\":%d,\"malloc_errno_is_enomem\":%s,"
        "\"mmap_failed\":%s,\"mmap_errno\":%d,\"mmap_errno_is_enomem\":%s,"
        "\"after_getrlimit_ok\":%s,\"effective_after_bytes\":%llu,\"hard_after_bytes\":%llu,"
        "\"caps_unchanged\":%s,\"status\":\"%s\"}\n",
        (unsigned long long)PROBE_LIMIT_BYTES,
        before_ok ? "true" : "false",
        (unsigned long long)before.rlim_cur,
        (unsigned long long)before.rlim_max,
        cap_ok ? "true" : "false",
        (unsigned long long)request_bytes,
        malloc_failed ? "true" : "false", malloc_errno,
        malloc_errno == ENOMEM ? "true" : "false",
        mmap_failed ? "true" : "false", mmap_errno,
        mmap_errno == ENOMEM ? "true" : "false",
        after_ok ? "true" : "false",
        (unsigned long long)after.rlim_cur,
        (unsigned long long)after.rlim_max,
        caps_unchanged ? "true" : "false",
        pass ? "PASS" : "FAIL");
    if (length < 0 || (size_t)length >= sizeof(json)) return 2;
    if (!write_all(STDOUT_FILENO, json, (size_t)length)) return 3;
    return pass ? 0 : 1;
}
