// Lee exclusivamente la copia JPEG local ya orientada y sin metadatos.
// El panel conserva términos resumidos para buscar, nunca este texto como evidencia.
import Foundation
import Vision

guard CommandLine.arguments.count == 2 else { exit(2) }
let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.recognitionLanguages = ["es-ES", "en-US"]
request.usesLanguageCorrection = false
let url = URL(fileURLWithPath: CommandLine.arguments[1])
let handler = VNImageRequestHandler(url: url, options: [:])
do {
    try handler.perform([request])
    let lines = (request.results ?? []).compactMap { observation -> String? in
        guard let line = observation.topCandidates(1).first, line.confidence >= 0.5 else {
            return nil
        }
        return line.string
    }
    print(lines.joined(separator: " ").prefix(3000))
} catch {
    exit(1)
}
