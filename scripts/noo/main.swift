import Foundation
import JetlinkServer

guard CommandLine.arguments.count == 2 else { exit(2) }
try NOOReplay.run(URL(fileURLWithPath: CommandLine.arguments[1]))
