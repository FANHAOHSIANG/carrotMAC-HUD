// Compile with the pinned JetlinkONNX sources only. No ORT or server dependency.
import Foundation

@main
enum PrepareGraph {
  static func main() throws {
    let args = CommandLine.arguments
    guard args.count == 4 else { throw CheckError.usage }
    let source = URL(fileURLWithPath: args[1])
    let destination = URL(fileURLWithPath: args[2], isDirectory: true)
    let mode = args[3]
    guard ["ane", "ane-both", "coreml"].contains(mode) else { throw CheckError.usage }
    try FileManager.default.createDirectory(at: destination, withIntermediateDirectories: true)
    let report = try CoreMLPreparation.prepare(
      source: source, into: destination, layout: mode == "coreml" ? .whole : .split,
      policyOnNeuralEngine: mode == "ane-both",
      cacheKey: { CoreMLPreparation.cacheKey(stem: "offlineR3" + mode, part: $0) })
    let names = report.parts.map { $0.name }
    let expected = mode == "coreml" ? ["model"] : ["vision", "policy"]
    guard names == expected, report.retypedImages, report.stripped == 1 else { throw CheckError.contract }
    print("Graph preparation only / \(source.lastPathComponent) / \(mode)")
    for part in report.parts {
      print("\(part.name) initializer bytes = \(part.weightBytes)")
    }
    if mode != "coreml", report.parts[0].weightBytes == 0 { throw CheckError.emptyVision }
  }

  enum CheckError: Error { case usage, contract, emptyVision }
}
