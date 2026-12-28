import Foundation
import JetlinkServer

guard CommandLine.arguments.count == 2 else { exit(2) }
do {
  try NOOReplay.run(URL(fileURLWithPath: CommandLine.arguments[1]))
} catch {
  FileHandle.standardError.write(Data("NOO replay failed: \(error)\n".utf8))
  exit(1)
}
