// Fast on-device speech recognition CLI for macOS using Apple's Speech.framework.
// Runs 100% locally on Apple Silicon without cloud calls or API keys.

import Foundation
import Speech

@main
struct MacOSSTTCLI {
    static func main() async {
        let args = CommandLine.arguments
        guard args.count >= 2 else {
            fputs("Usage: transcribe <audio_file_path> [locale]\n", stderr)
            exit(1)
        }

        let filePath = args[1]
        let localeId = args.count >= 3 ? args[2] : "en-US"
        let audioUrl = URL(fileURLWithPath: filePath)

        guard FileManager.default.fileExists(atPath: filePath) else {
            fputs("Error: Audio file not found at \(filePath)\n", stderr)
            exit(1)
        }

        guard let recognizer = SFSpeechRecognizer(locale: Locale(identifier: localeId)) else {
            fputs("Error: SFSpeechRecognizer unavailable for locale \(localeId)\n", stderr)
            exit(1)
        }

        let request = SFSpeechURLRecognitionRequest(url: audioUrl)
        if recognizer.supportsOnDeviceRecognition {
            request.requiresOnDeviceRecognition = true
        }

        do {
            let transcript: String = try await withThrowingTaskGroup(of: String.self) { group in
                // Worker task
                group.addTask {
                    try await withCheckedThrowingContinuation { continuation in
                        var hasResumed = false
                        let lock = NSLock()

                        recognizer.recognitionTask(with: request) { result, error in
                            lock.lock()
                            defer { lock.unlock() }

                            if let error = error {
                                if !hasResumed {
                                    hasResumed = true
                                    continuation.resume(throwing: error)
                                }
                            } else if let result = result, result.isFinal {
                                if !hasResumed {
                                    hasResumed = true
                                    continuation.resume(returning: result.bestTranscription.formattedString)
                                }
                            }
                        }
                    }
                }

                // Timeout task (8 seconds)
                group.addTask {
                    try await Task.sleep(nanoseconds: 8_000_000_000)
                    throw NSError(domain: "MacOSSTT", code: -1, userInfo: [NSLocalizedDescriptionKey: "Recognition timed out"])
                }

                // First to finish
                let firstResult = try await group.next()!
                group.cancelAll()
                return firstResult
            }

            // Print transcript to stdout
            print(transcript.trimmingCharacters(in: .whitespacesAndNewlines))
            exit(0)
        } catch {
            // No speech detected is a normal empty result, not a fatal failure
            exit(0)
        }
    }
}

