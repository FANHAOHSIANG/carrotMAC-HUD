@0xbb1aadce88defce1;
# Read-only wire projection for the pinned cereal layout. Never serialize for vehicle use.
struct Event {
  ns @0 :UInt64;
  kind @1 :UInt16;
  valid @2 :Bool = true;
  payload @3 :AnyPointer;
}
struct Frame {
  address @0 :UInt32;
  pad @1 :UInt16;
  dat @2 :Data;
  src @3 :UInt8;
}
struct Car {
  speed @0 :Float32;
  pad1 @1 :UInt32;
  pad2 @2 :UInt16;
  gear @3 :UInt16;
  pad3 @4 :UInt32;
  steering @5 :Float32;
  pad4 @6 :UInt32;
  pad5 @7 :UInt64;
  pad6 @8 :UInt64;
  pad7 @9 :UInt32;
  flags @10 :UInt32;
  pad8 @11 :UInt64;
  pad9 @12 :UInt64;
  pad10 @13 :UInt64;
  pad11 @14 :UInt64;
  pad12 @15 :UInt64;
  pad13 @16 :UInt64;
  pad14 @17 :UInt64;
  pad15 @18 :UInt64;
  pad16 @19 :UInt64;
  pad17 @20 :UInt64;
  pad18 @21 :UInt64;
  leftRearLongDist @22 :Float32;
  rightRearLongDist @23 :Float32;
  leftRearLatDist @24 :Float32;
  rightRearLatDist @25 :Float32;
}
struct Tracks {
  unused @0 :AnyPointer;
  points @1 :List(Point);
  errors @2 :AnyPointer;
  faults @3 :Faults;
  display @4 :List(Point);
  flipped @5 :Bool;
  hasDisplay @6 :Bool;
}
struct Faults {
  canError @0 :Bool;
  radarFault @1 :Bool;
  wrongConfig @2 :Bool;
  unavailable @3 :Bool;
}
struct Point {
  id @0 :UInt64;
  x @1 :Float32;
  y @2 :Float32;
  v @3 :Float32;
  pad1 @4 :UInt32;
  pad2 @5 :UInt32;
  measured @6 :Bool;
  source @7 :UInt16;
}
