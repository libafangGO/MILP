import type { DashboardData } from "@/api/types";
import type { CSSProperties } from "react";
import { formatPower, storageState } from "@/features/shared/viewModel";
import gridNode from "@/assets/energy-node-grid.png";
import loadNode from "@/assets/energy-node-load.png";
import pvNode from "@/assets/energy-node-pv.png";
import storageNode from "@/assets/energy-node-storage.png";

interface FlowPath {
  id: string;
  d: string;
  powerKw: number;
}

const factoryIsometricAngleStyle = {
  "--factory-isometric-angle": "perspective(620px) rotateX(5deg) rotateZ(0.4deg)",
} as CSSProperties;

export function EnergyFlowScene({ data }: { data: DashboardData }) {
  const { overview } = data;
  const storageBranch = data.flow.branches.find((branch) => branch.id === "storage_to_bus");
  const storagePower = storageBranch?.power_kw ?? 0;
  const storageSignedPower = storageBranch?.direction === "CHARGE" ? -storagePower : storagePower;
  const storagePath = storageSignedPower < 0
    ? "M405 310 L465 310 L485 290 L425 230 L360 230"
    : "M360 230 L425 230 L485 290 L465 310 L405 310";
  const paths: FlowPath[] = [
    { id: "grid", d: "M170 180 L285 180 L345 240", powerKw: overview.grid_import_kw },
    { id: "pv", d: "M140 275 L260 275 L345 190 L420 190", powerKw: overview.pv_kw },
    { id: "load", d: "M345 240 L455 240 L500 195", powerKw: overview.load_kw },
    { id: "storage", d: storagePath, powerKw: storagePower },
  ];

  return <div className="energy-scene flow-scene">
    <img className="equipment-node equipment-node-grid" style={factoryIsometricAngleStyle} src={gridNode} alt="电网模型" />
    <img className="equipment-node equipment-node-load" style={factoryIsometricAngleStyle} src={loadNode} alt="园区负荷模型" />
    <img className="equipment-node equipment-node-pv" style={factoryIsometricAngleStyle} src={pvNode} alt="光伏模型" />
    <img className="equipment-node equipment-node-storage" style={factoryIsometricAngleStyle} src={storageNode} alt="储能模型" />
    <div className="power-label grid-label" data-anchor="base-left"><strong>电网</strong><span>当前功率 <b>{formatPower(overview.grid_import_kw)}</b></span></div>
    <div className="power-label load-label" data-anchor="base-right"><strong>园区负荷</strong><span>当前功率 <b>{formatPower(overview.load_kw)}</b></span></div>
    <div className="power-label pv-label" data-anchor="base-left"><strong>光伏</strong><span>当前出力 <b>{formatPower(overview.pv_kw)}</b></span></div>
    <div className="power-label storage-label" data-anchor="base-bottom"><strong>储能 · {storageState(storageSignedPower)}</strong><span>当前功率 <b>{formatPower(storagePower)}</b></span></div>
    <svg className="flow-lines" viewBox="0 0 720 430" preserveAspectRatio="none" aria-label="园区实时能源流向">
      {paths.map((path) => <g className={`flow-path ${path.powerKw > 0.01 ? "active" : "inactive"}`} data-flow-id={path.id} key={path.id}>
        <path className="flow-guide" d={path.d} />
        {path.powerKw > 0.01 && <><path className="flow-energy" d={path.d} /><circle className="flow-particle" r="3.2"><animateMotion dur="2.4s" path={path.d} repeatCount="indefinite" /></circle></>}
      </g>)}
    </svg>
    <span className="soc-label">SOC <b>{overview.soc_percent.toFixed(0)}%</b></span>
  </div>;
}
