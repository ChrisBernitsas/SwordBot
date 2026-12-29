#import <AppKit/AppKit.h>
#import <ApplicationServices/ApplicationServices.h>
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
    pid_t front = NSWorkspace.sharedWorkspace.frontmostApplication.processIdentifier;
    if (front != pid) {
        fprintf(stderr, "Expected Minecraft PID %d in front; macOS reports PID %d.\n", pid, front);
        exit(1);
    }
}

static void place_on_display(AXUIElementRef window) {
    CFTypeRef raw_position = NULL, raw_size = NULL;
    CGPoint position;
    CGSize size;
    if (AXUIElementCopyAttributeValue(window, kAXPositionAttribute, &raw_position) == kAXErrorSuccess &&
        AXUIElementCopyAttributeValue(window, kAXSizeAttribute, &raw_size) == kAXErrorSuccess &&
        CFGetTypeID(raw_position) == AXValueGetTypeID() && CFGetTypeID(raw_size) == AXValueGetTypeID() &&
        AXValueGetValue((AXValueRef)raw_position, kAXValueCGPointType, &position) &&
        AXValueGetValue((AXValueRef)raw_size, kAXValueCGSizeType, &size)) {
        CGPoint center = CGPointMake(position.x + size.width / 2, position.y + size.height / 2);
        uint32_t count = 0;
        CGDirectDisplayID display;
        if (CGGetDisplaysWithPoint(center, 1, &display, &count) == kCGErrorSuccess && count == 0) {
            CGRect main = CGDisplayBounds(CGMainDisplayID());
            CGPoint visible = CGPointMake(CGRectGetMinX(main) + MAX(0, (main.size.width - size.width) / 2),
                                         CGRectGetMinY(main) + MAX(24, (main.size.height - size.height) / 2));
            AXValueRef adjusted = AXValueCreate(kAXValueCGPointType, &visible);
            AXUIElementSetAttributeValue(window, kAXPositionAttribute, adjusted);
            CFRelease(adjusted);
        }
    }
    if (raw_position != NULL) CFRelease(raw_position);
    if (raw_size != NULL) CFRelease(raw_size);
}

static void raise_game(pid_t pid, bool ensure_window) {
    if (!ensure_window && NSWorkspace.sharedWorkspace.frontmostApplication.processIdentifier == pid) return;
    NSRunningApplication *app = [NSRunningApplication runningApplicationWithProcessIdentifier:pid];
    [app activateWithOptions:0];
    if (AXIsProcessTrusted()) {
        AXUIElementRef target = AXUIElementCreateApplication(pid);
        AXUIElementSetAttributeValue(target, kAXFrontmostAttribute, kCFBooleanTrue);
        CFTypeRef mainWindow = NULL;
        if (AXUIElementCopyAttributeValue(target, kAXMainWindowAttribute, &mainWindow) == kAXErrorSuccess) {
            if (CFGetTypeID(mainWindow) == AXUIElementGetTypeID()) {
                if (ensure_window) place_on_display((AXUIElementRef)mainWindow);
                AXUIElementPerformAction((AXUIElementRef)mainWindow, kAXRaiseAction);
            }
            CFRelease(mainWindow);
        } else {
            CFTypeRef windows = NULL;
            if (AXUIElementCopyAttributeValue(target, kAXWindowsAttribute, &windows) == kAXErrorSuccess) {
                if (CFGetTypeID(windows) == CFArrayGetTypeID() && CFArrayGetCount(windows) == 1) {
                    AXUIElementRef window = (AXUIElementRef)CFArrayGetValueAtIndex(windows, 0);
                    if (ensure_window) place_on_display(window);
                    AXUIElementSetAttributeValue(target, kAXMainWindowAttribute, window);
                    AXUIElementPerformAction(window, kAXRaiseAction);
                }
                CFRelease(windows);
            }
        }
        CFRelease(target);
    }
    for (int i = 0; i < 30 && NSWorkspace.sharedWorkspace.frontmostApplication.processIdentifier != pid; i++) {
        [NSRunLoop.currentRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:.05]];
    }
    require_focus(pid);
}

static void post(CGEventRef event, pid_t pid) {
    if (event == NULL) exit(1);
    CGEventPostToPid(pid, event);
    CFRelease(event);
}

static void mouse(CGPoint point, CGEventType type, NSString *route) {
    CGEventRef event = CGEventCreateMouseEvent(NULL, type, point, kCGMouseButtonLeft);
    if (event == NULL) exit(1);
    CGEventSetIntegerValueField(event, kCGMouseEventClickState, 1);
    CGEventPost([route isEqualToString:@"session"] ? kCGSessionEventTap : kCGHIDEventTap, event);
    CFRelease(event);
}

static CGPoint game_window_point(pid_t pid, const CGPoint *requested) {
    CFArrayRef windows = CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements,
                                                   kCGNullWindowID);
    NSMutableArray<NSValue *> *covers = [NSMutableArray array];
    for (NSDictionary *window in (__bridge NSArray *)windows) {
        if ([window[(__bridge NSString *)kCGWindowLayer] intValue] != 0) continue;
        CGRect bounds;
        if (!CGRectMakeWithDictionaryRepresentation((__bridge CFDictionaryRef)window[(__bridge NSString *)kCGWindowBounds],
                                                    &bounds)) continue;
        if ([window[(__bridge NSString *)kCGWindowOwnerPID] intValue] != pid) {
            [covers addObject:[NSValue valueWithRect:NSRectFromCGRect(bounds)]];
        } else if (bounds.size.width > 150 && bounds.size.height > 150) {
            const CGPoint center = CGPointMake(CGRectGetMidX(bounds), CGRectGetMidY(bounds));
            const double dx = bounds.size.width / 4, dy = bounds.size.height / 4;
            const CGPoint points[] = {requested == NULL ? center : *requested, CGPointMake(center.x - dx, center.y - dy),
                CGPointMake(center.x + dx, center.y - dy), CGPointMake(center.x - dx, center.y + dy),
                CGPointMake(center.x + dx, center.y + dy), CGPointMake(center.x - dx, center.y),
                CGPointMake(center.x + dx, center.y), CGPointMake(center.x, center.y - dy), CGPointMake(center.x, center.y + dy)};
            size_t length = requested == NULL ? sizeof(points) / sizeof(points[0]) : 1;
            for (size_t i = 0; i < length; i++) {
                bool clear = CGRectContainsPoint(CGRectInset(bounds, 4, 30), points[i]);
                for (NSValue *value in covers) clear &= !CGRectContainsPoint(NSRectToCGRect(value.rectValue), points[i]);
                uint32_t count = 0;
                CGDirectDisplayID display;
                if (clear && CGGetDisplaysWithPoint(points[i], 1, &display, &count) == kCGErrorSuccess && count == 1) {
                    CFRelease(windows);
                    return points[i];
                }
            }
            break;
        }
    }
    if (windows != NULL) CFRelease(windows);
    fprintf(stderr, "No safe click position in the unobstructed Minecraft window for PID %d.\n", pid);
    exit(1);
}

int main(int argc, const char **argv) {
    @autoreleasepool {
        NSString *mode = argc > 1 ? @(argv[1]) : @"probe";
        if ([mode isEqualToString:@"probe"] && argc == 2) {
            printf("Quartz posting permission: %s\n", CGPreflightPostEventAccess() ? "granted" : "missing");
            return CGPreflightPostEventAccess() ? 0 : 1;
        }
        if (argc < 3) return 1;
        pid_t pid = (pid_t)atoi(argv[2]);
        if (pid <= 1) return 1;
        if ([mode isEqualToString:@"quit"] && argc == 3) {
            NSRunningApplication *app = [NSRunningApplication runningApplicationWithProcessIdentifier:pid];
            NSString *path = app.executableURL.path.lowercaseString;
            if (![path hasSuffix:@"/bin/java"] ||
                (![path containsString:@"/.lunarclient/"] && ![path containsString:@"/polyfrost/oneclient/"])) {
                fprintf(stderr, "The process is not an identified Lunar or OneClient game.\n");
                return 1;
            }
            return [app terminate] ? 0 : 1;
        }
        if (!has_local_game_socket(pid)) {
            fprintf(stderr, "The selected process has no established loopback game connection.\n");
            return 1;
        }
        bool focus_input = [mode isEqualToString:@"focus-input"];
        if (([mode isEqualToString:@"focus"] || focus_input) && argc == 3) {
            raise_game(pid, true);
            if (focus_input && CGPreflightPostEventAccess() &&
                CGWarpMouseCursorPosition(game_window_point(pid, NULL)) != kCGErrorSuccess) {
                fprintf(stderr, "Cannot place the cursor in the test client's visible window.\n");
                return 1;
            }
            return 0;
        }
        int gap = argc >= 4 ? atoi(argv[3]) : 0;
        NSString *route = argc == 5 ? @(argv[4]) : @"hid";
        if (![@[@"hid", @"session"] containsObject:route]) return 1;
        if (!CGPreflightPostEventAccess()) {
            fprintf(stderr, "Quartz posting permission is required for the measured clicks.\n");
            return 1;
        }
        raise_game(pid, false);
        if ([mode isEqualToString:@"walk"] && gap >= 50 && gap <= 650) {
            // ANSI W, the default forward binding. Verify it from the recorder.
            post(CGEventCreateKeyboardEvent(NULL, 13, true), pid);
            usleep((useconds_t)gap * 1000);
            post(CGEventCreateKeyboardEvent(NULL, 13, false), pid);
            return 0;
        }
        if ([mode isEqualToString:@"quiet"] && gap == 0) {
            usleep(160000);
            return 0;
        }
        if ([mode isEqualToString:@"jump-probe"] && gap >= -1 && gap <= 160) {
            require_focus(pid);
            puts("ready");
            fflush(stdout);
            // The caller acknowledges that the localhost arrow command has been queued.
            if (getchar() != '\n') return 1;
            if (gap >= 0) {
                usleep((useconds_t)gap * 1000);
                require_focus(pid);
                post(CGEventCreateKeyboardEvent(NULL, 49, true), pid);
                usleep(115000);
                post(CGEventCreateKeyboardEvent(NULL, 49, false), pid);
            }
            return 0;
        }
        bool cadence = [mode isEqualToString:@"cadence"];
        bool unbudgeted = [mode isEqualToString:@"cadence-unlimited"];
        bool burst = cadence || unbudgeted;
        if (burst && gap != 80) return 1;
        bool single = [mode isEqualToString:@"tap"] && gap == 0;
        bool triple = [mode isEqualToString:@"triple"];
        if (!burst && !single && ((!triple && ![mode isEqualToString:@"pair"]) || gap < 5 || gap > 250)) return 1;
        CGEventRef location = CGEventCreate(NULL);
        if (location == NULL) return 1;
        CGPoint point = CGEventGetLocation(location);
        CFRelease(location);
        game_window_point(pid, &point);
        useconds_t dwell = burst ? 3000 : single ? 12000 : (useconds_t)MIN(10000, gap * 500);
        int count = burst ? 36 : single ? 1 : triple ? 3 : 2;
        uint64_t sent[36] = {0};
        int budget_waits = 0;
        uint64_t last = 0;
        for (int i = 0; i < count; ++i) {
            if (i) {
                uint64_t due = burst ? (i % 3 ? last + 7000000 : sent[i - 3] + 80000000)
                                     : last + (uint64_t)gap * 1000000;
                if (cadence && i % 3 == 0 && i >= 30) {
                    uint64_t refill = sent[i - 28] + 1000000000;
                    if (refill > due) {
                        due = refill;
                        budget_waits++;
                    }
                }
                uint64_t now = clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW);
                while (now < due) {
                    usleep((useconds_t)((due - now + 999) / 1000));
                    now = clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW);
                }
            }
            require_focus(pid);
            uint64_t posted = clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW);
            mouse(point, kCGEventLeftMouseDown, route);
            usleep(dwell);
            mouse(point, kCGEventLeftMouseUp, route);
            sent[i] = posted;
            if (i && !burst) printf("%s%.6f", i == 1 ? "" : " ", (posted - last) / 1000000.0);
            last = posted;
        }
        if (burst) {
            printf("{\"budget_waits\":%d,\"posted_ns\":[", budget_waits);
            for (int i = 0; i < count; ++i) printf("%s%llu", i ? "," : "", (unsigned long long)sent[i]);
            puts("]}");
        } else if (!single) printf("\n");
        return 0;
    }
}
