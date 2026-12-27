#import <AppKit/AppKit.h>
#import <CoreGraphics/CoreGraphics.h>
#include <time.h>
#include <unistd.h>

static bool has_local_game_socket(pid_t pid) {
    NSTask *task = [NSTask new];
    task.executableURL = [NSURL fileURLWithPath:@"/usr/sbin/lsof"];
    task.arguments = @[@"-nP", @"-a", @"-p", @(pid).stringValue, @"-iTCP:25565",
                       @"-sTCP:ESTABLISHED", @"-Fn"];
    NSPipe *output = [NSPipe pipe];
    task.standardOutput = output;
    if (![task launchAndReturnError:NULL]) return false;
    NSData *data = [output.fileHandleForReading readDataToEndOfFile];
    [task waitUntilExit];
    NSString *rows = [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding];
    return task.terminationStatus == 0 && rows != nil &&
        [rows rangeOfString:@"(?m)^n127\\.0\\.0\\.1:[0-9]+->127\\.0\\.0\\.1:25565$"
                    options:NSRegularExpressionSearch].location != NSNotFound;
}

static void require_focus(pid_t pid) {
    if (NSWorkspace.sharedWorkspace.frontmostApplication.processIdentifier != pid) {
        fprintf(stderr, "The selected Minecraft process is not frontmost.\n");
        exit(1);
    }
}

static void post(CGEventRef event, pid_t pid) {
    if (event == NULL) exit(1);
    CGEventPostToPid(pid, event);
    CFRelease(event);
}

static void mouse(pid_t pid, CGPoint point, CGEventType type) {
    CGEventRef event = CGEventCreateMouseEvent(NULL, type, point, kCGMouseButtonLeft);
    if (event != NULL) CGEventSetIntegerValueField(event, kCGMouseEventClickState, 1);
    post(event, pid);
}

int main(int argc, const char **argv) {
    @autoreleasepool {
        NSString *mode = argc > 1 ? @(argv[1]) : @"probe";
        if ([mode isEqualToString:@"probe"] && argc == 2) {
            printf("Quartz posting permission: %s\n", CGPreflightPostEventAccess() ? "granted" : "missing");
            return CGPreflightPostEventAccess() ? 0 : 1;
        }
        if (argc < 3 || !CGPreflightPostEventAccess()) return 1;
        pid_t pid = (pid_t)atoi(argv[2]);
        if (pid <= 1) return 1;
        if (!has_local_game_socket(pid)) {
            fprintf(stderr, "The selected process has no established loopback game connection.\n");
            return 1;
        }
        if ([mode isEqualToString:@"toggle"] && argc == 3) {
            NSRunningApplication *app = [NSRunningApplication runningApplicationWithProcessIdentifier:pid];
            [app activateWithOptions:0];
            for (int i = 0; i < 30 && NSWorkspace.sharedWorkspace.frontmostApplication.processIdentifier != pid; i++) {
                [NSRunLoop.currentRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:.05]];
            }
            require_focus(pid);
            // ANSI J, the passive recorder's default key.
            post(CGEventCreateKeyboardEvent(NULL, 38, true), pid);
            usleep(20 * 1000);
            post(CGEventCreateKeyboardEvent(NULL, 38, false), pid);
            return 0;
        }
        int gap = argc == 4 ? atoi(argv[3]) : 0;
        if (![mode isEqualToString:@"pair"] || gap < 5 || gap > 250) return 1;
        require_focus(pid);
        CGEventRef current = CGEventCreate(NULL);
        if (current == NULL) return 1;
        CGPoint point = CGEventGetLocation(current);
        CFRelease(current);
        uint64_t first = clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW);
        mouse(pid, point, kCGEventLeftMouseDown);
        usleep(2000);
        mouse(pid, point, kCGEventLeftMouseUp);
        uint64_t second_at = first + (uint64_t)gap * 1000000;
        uint64_t now = clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW);
        if (now < second_at) usleep((useconds_t)((second_at - now) / 1000));
        require_focus(pid);
        uint64_t second = clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW);
        mouse(pid, point, kCGEventLeftMouseDown);
        usleep(2000);
        mouse(pid, point, kCGEventLeftMouseUp);
        printf("%.6f\n", (second - first) / 1000000.0);
        return 0;
    }
}
