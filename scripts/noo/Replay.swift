// Built only in a temporary JetlinkKit checkout for a disconnected replay.
// No listener, device enumeration, active App session or production greeting.
#if os(macOS)
import Darwin
#else
import Glibc
#endif
import Foundation
import JetlinkKit

package enum NOOReplay {
  // Select only a complete, known replay profile. Never translate a live offer.
  private static func matches(_ hello: [String: Any]) -> Bool {
    let token = "carrot_mac_noo_v8_replay_v1"
    let old = "carrot_springbock_noo_v8_px422_bsd"
    let latest = "carrot_springbock_noo_v8_px4225_bsd"
    let rev425 = "4e49f4939dae55b89e26fe1405ece6fd6cab50d66d7602eb0c2592d4e1f7a5ce"
    guard hello.count == 2, let weights = hello[token] as? String else { return false }
    return (weights == CarrotPX.weights && hello[old] as? String == CarrotPX.spec)
        || (weights == rev425 && hello[latest] as? String == CarrotPX.spec)
  }

  private static func readExactly(_ count: Int, from input: FileHandle) throws -> Data {
    var result = Data()
    while result.count < count {
      guard let piece = try input.read(upToCount: count - result.count), !piece.isEmpty else {
        throw CarrotPX.Failure.unavailable
      }
      result.append(piece)
    }
    return result
  }

  package static func run(_ launcher: URL) throws {
    #if os(Linux)
    _ = signal(SIGPIPE, SIG_IGN)
    #endif
    var address = sockaddr_un()
    var size = socklen_t(MemoryLayout<sockaddr_un>.size)
    let local = withUnsafeMutablePointer(to: &address) {
      $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { getpeername(0, $0, &size) }
    }
    guard local == 0, Int32(address.sun_family) == AF_UNIX else { throw CarrotPX.Failure.invalid }
    let io = FileHandle.standardInput
    let server = CarrotPX(launcher: launcher)
    let owner = UUID()
    defer { server.release(owner) }
    var last: UInt32 = 0
    while true {
      let raw = try readExactly(12, from: io)
      let fields = raw.withUnsafeBytes { (p: UnsafeRawBufferPointer) in
        [0, 4, 8].map { UInt32(littleEndian: p.loadUnaligned(fromByteOffset: $0, as: UInt32.self)) }
      }
      let kind = fields[0], seq = fields[1], count = Int(fields[2])
      if kind == 0 && seq == 0 && count == 0 { return }
      guard [1, 3, 8, 12].contains(kind), seq > last, last > 0 || kind == 1,
            count <= (kind == 8 ? 4194304 : 65536) else { throw CarrotPX.Failure.invalid }
      last = seq
      let payload = try readExactly(count, from: io)
      if kind == 1 {
        guard let object = try JSONSerialization.jsonObject(with: payload) as? [String: Any],
              let hello = object["client"] as? [String: Any],
              matches(hello) else { throw CarrotPX.Failure.invalid }
      }
      // The first HELLO can wait while the local worker verifies its model.
      let deadline = ProcessInfo.processInfo.systemUptime + 600
      while true {
        do {
          let (type, bytes) = try payload.withUnsafeBytes { (p: UnsafeRawBufferPointer) in
            let msg = Message(msgType: UInt16(kind), seq: seq, flags: 0, payload: p)
            return try server.exchange(msg, id: owner)
          }
          let head = [UInt32(type.rawValue), seq, UInt32(bytes.count)].map { $0.littleEndian }
          try head.withUnsafeBytes { try io.write(contentsOf: Data($0)) }
          try io.write(contentsOf: bytes)
          break
        } catch CarrotPX.Failure.warming {
          guard kind == 1 && ProcessInfo.processInfo.systemUptime < deadline else { throw CarrotPX.Failure.expired }
        } catch CarrotPX.Failure.expired {
          FileHandle.standardError.write(Data("JetLink replay exceeded the exchange deadline at request \(seq), type \(kind)\n".utf8))
          throw CarrotPX.Failure.expired
        }
      }
    }
  }
}
