"use client";

import { useRef } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { ContactShadows, Environment, OrbitControls } from "@react-three/drei";
import type { Mesh } from "three";

interface Dispenser3DProps {
  tankPercent: number; // 0..100
  flowRate?: number; // L/min
  isFault?: boolean;
  isHardware?: boolean;
  height?: number;
}

function MachineAssembly({
  tankPercent,
  flowRate = 0,
  isFault = false,
  isHardware = false,
}: Omit<Dispenser3DProps, "height">) {
  const rotorRef = useRef<Mesh>(null);
  const liquidRef = useRef<Mesh>(null);
  const beaconRef = useRef<Mesh>(null);

  const clampedPct = Math.max(0.04, Math.min(1, tankPercent / 100));
  const liquidHeight = 1.65 * clampedPct;
  const liquidY = -0.55 + liquidHeight / 2;

  useFrame((state, delta) => {
    // Turbine rotor spins proportionally to live flow sensor L/min
    if (rotorRef.current) {
      const speed = isFault ? 0 : Math.max(0.2, flowRate * 1.4);
      rotorRef.current.rotation.y += delta * speed;
    }
    if (liquidRef.current && flowRate > 0) {
      liquidRef.current.scale.y = 1 + Math.sin(state.clock.elapsedTime * 5) * 0.015;
    }
    if (beaconRef.current && isFault) {
      const s = 1 + Math.sin(state.clock.elapsedTime * 8) * 0.18;
      beaconRef.current.scale.set(s, s, s);
    }
  });

  const accentColor = isFault ? "#fb7185" : isHardware ? "#34d399" : "#22d3ee";

  return (
    <group position={[0, -0.2, 0]}>
      {/* Pedestal base */}
      <mesh position={[0, -1.15, 0]} castShadow receiveShadow>
        <boxGeometry args={[1.6, 0.25, 1.3]} />
        <meshStandardMaterial color="#0b1224" metalness={0.8} roughness={0.28} />
      </mesh>

      {/* Rear spine housing */}
      <mesh position={[0, 0.2, -0.48]} castShadow>
        <boxGeometry args={[1.38, 2.5, 0.26]} />
        <meshStandardMaterial color="#111c36" metalness={0.75} roughness={0.32} />
      </mesh>

      {/* Side vertical pillars */}
      {[-0.65, 0.65].map((x) => (
        <mesh key={x} position={[x, 0.2, 0.05]} castShadow>
          <boxGeometry args={[0.12, 2.5, 0.92]} />
          <meshStandardMaterial color="#0e172e" metalness={0.82} roughness={0.25} />
        </mesh>
      ))}

      {/* Top sensor crown */}
      <mesh position={[0, 1.5, 0]} castShadow>
        <boxGeometry args={[1.55, 0.28, 1.2]} />
        <meshStandardMaterial color="#0f172a" metalness={0.85} roughness={0.2} />
      </mesh>

      {/* Status beacon strip */}
      <mesh ref={beaconRef} position={[0, 1.52, 0.61]}>
        <boxGeometry args={[1.1, 0.07, 0.04]} />
        <meshStandardMaterial
          color={accentColor}
          emissive={accentColor}
          emissiveIntensity={isFault ? 2.4 : 1.6}
        />
      </mesh>

      {/* Transparent glass chamber */}
      <mesh position={[0, 0.28, 0.06]}>
        <cylinderGeometry args={[0.5, 0.5, 1.78, 36]} />
        <meshPhysicalMaterial
          color="#a5f3fc"
          transparent
          opacity={0.18}
          roughness={0.08}
          metalness={0.05}
          transmission={0.72}
          thickness={0.3}
        />
      </mesh>

      {/* Dynamic metered water level cylinder */}
      <mesh ref={liquidRef} position={[0, liquidY, 0.06]}>
        <cylinderGeometry args={[0.45, 0.45, liquidHeight, 32]} />
        <meshStandardMaterial
          color={isFault ? "#f43f5e" : "#06b6d4"}
          emissive={isFault ? "#e11d48" : "#0891b2"}
          emissiveIntensity={0.45}
          transparent
          opacity={0.82}
          roughness={0.12}
        />
      </mesh>

      {/* Hall-effect flow sensor turbine ring */}
      <mesh ref={rotorRef} position={[0, 1.25, 0.06]} rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[0.32, 0.045, 16, 28]} />
        <meshStandardMaterial
          color="#a78bfa"
          emissive="#8b5cf6"
          emissiveIntensity={flowRate > 0 ? 1.5 : 0.35}
          metalness={0.6}
          roughness={0.2}
        />
      </mesh>

      {/* Dispensing nozzle */}
      <mesh position={[0, -0.78, 0.25]}>
        <cylinderGeometry args={[0.06, 0.045, 0.26, 20]} />
        <meshStandardMaterial color="#94a3b8" metalness={0.92} roughness={0.15} />
      </mesh>
    </group>
  );
}

export function Dispenser3D({
  tankPercent,
  flowRate = 0,
  isFault = false,
  isHardware = false,
  height = 380,
}: Dispenser3DProps) {
  return (
    <div
      style={{ height }}
      className="relative w-full overflow-hidden rounded-2xl border border-cyan-400/20 bg-slate-950/60"
    >
      <Canvas camera={{ position: [2.7, 1.4, 3.6], fov: 36 }} shadows>
        <ambientLight intensity={0.45} />
        <directionalLight position={[4, 6, 4]} intensity={1.1} color="#e0f2fe" castShadow />
        <pointLight position={[-3, 2, 3]} intensity={1.2} color="#22d3ee" />
        <pointLight position={[3, -1, -2]} intensity={0.8} color="#8b5cf6" />
        <MachineAssembly
          tankPercent={tankPercent}
          flowRate={flowRate}
          isFault={isFault}
          isHardware={isHardware}
        />
        <ContactShadows position={[0, -1.48, 0]} opacity={0.5} scale={5} blur={2} />
        <OrbitControls enableZoom={false} autoRotate autoRotateSpeed={0.9} maxPolarAngle={Math.PI / 1.9} />
        <Environment preset="city" />
      </Canvas>
      <div className="pointer-events-none absolute bottom-3 left-3 rounded-full border border-white/10 bg-slate-950/75 px-3 py-1 font-mono text-[10px] text-cyan-200 backdrop-blur">
        Interactive 3D • Drag to Rotate • Flow Turbine: {flowRate.toFixed(1)} L/m
      </div>
    </div>
  );
}
