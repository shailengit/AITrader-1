import { useState } from "react";
import { motion } from "framer-motion";
import { StepSidebar } from "../../components/strategy-lab/StepSidebar";
import { StepBacktest } from "./StepBacktest";
import { StepDeploy } from "./StepDeploy";
import { StepLibrary } from "./StepLibrary";
import "../../components/strategy-lab/lab.css";

const STEPS = [
  { id: 0, label: "Library", meta: "Saved" },
  { id: 1, label: "Backtest", meta: "Run" },
  { id: 2, label: "Deploy", meta: "Ship" },
] as const;

export default function StrategyLabPage() {
  const [activeStep, setActiveStep] = useState<number>(0);
  const [selectedStrategyPath, setSelectedStrategyPath] = useState<string | null>(null);
  const [selectedExperimentId, setSelectedExperimentId] = useState<string | null>(null);

  const handleSelectStrategy = (path: string) => {
    setSelectedStrategyPath(path);
    // Clicking "Run" in the Library starts a FRESH backtest. If we don't clear
    // the saved batch, StepBacktest resumes the previous (possibly complete)
    // batch and auto-advances straight to Deploy instead of showing Backtest.
    sessionStorage.removeItem("strategy_lab_active_batch");
    setActiveStep(1);
  };

  const handleWinnerPicked = (experimentId: string) => {
    setSelectedExperimentId(experimentId);
    setActiveStep(2);
  };

  const handleSelectStep = (stepId: number) => {
    // Free navigation between tabs. Steps whose prerequisite isn't met yet
    // render a helpful empty state instead of silently blocking the click.
    setActiveStep(stepId);
  };

  return (
    <div className="slab flex h-full min-h-[calc(100vh-4rem)]">
      <StepSidebar
        steps={STEPS.map((s) => ({
          id: s.id,
          label: s.label,
          meta: s.meta,
          completed: s.id === 0 ? true : s.id === 1 ? !!selectedStrategyPath : !!selectedExperimentId,
          active: s.id === activeStep,
        }))}
        onSelect={handleSelectStep}
        sessionName={selectedStrategyPath ? selectedStrategyPath.split("/").pop() : undefined}
      />
      <main className="flex-1 overflow-y-auto">
        <motion.div
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.25, ease: "easeOut" }}
        >
          {activeStep === 0 ? (
            <StepLibrary key="step-0" onSelectStrategy={handleSelectStrategy} />
          ) : activeStep === 1 ? (
            selectedStrategyPath ? (
              <StepBacktest
                key={`step-1-${selectedStrategyPath}`}
                strategyClassPath={selectedStrategyPath}
                onWinnerPicked={handleWinnerPicked}
              />
            ) : (
              <StepEmptyState
                key="step-1-empty"
                eyebrow="// 01 · Backtest"
                title="Select a strategy first."
                lede="Pick a strategy from the Library to backtest it, or use the terminal to generate one with Claude Code."
                actionLabel="Go to Library"
                onAction={() => setActiveStep(0)}
              />
            )
          ) : activeStep === 2 ? (
            selectedStrategyPath && selectedExperimentId ? (
              <StepDeploy
                key={`step-2-${selectedStrategyPath}`}
                strategyClassPath={selectedStrategyPath}
                experimentId={selectedExperimentId}
                onDeployed={() => {}}
              />
            ) : (
              <StepEmptyState
                key="step-2-empty"
                eyebrow="// 02 · Deploy"
                title={selectedStrategyPath ? "Pick a winning run first." : "Select a strategy first."}
                lede={
                  selectedStrategyPath
                    ? "Run a backtest in the Backtest tab and pick a winner to deploy it."
                    : "Pick a strategy from the Library, backtest it, and pick a winner to deploy."
                }
                actionLabel={selectedStrategyPath ? "Go to Backtest" : "Go to Library"}
                onAction={() => setActiveStep(selectedStrategyPath ? 1 : 0)}
              />
            )
          ) : null}
        </motion.div>
      </main>
    </div>
  );
}

function StepEmptyState({ eyebrow, title, lede, actionLabel, onAction }: {
  eyebrow: string; title: string; lede: string; actionLabel: string; onAction: () => void;
}) {
  return (
    <div className="slab-page-body">
      <div className="slab-eyebrow slab-eyebrow--gold mb-3">{eyebrow}</div>
      <h1 className="slab-display slab-h2 mb-3">{title}</h1>
      <p className="slab-lede">{lede}</p>
      <button type="button" onClick={onAction} className="slab-btn slab-btn--primary" style={{ marginTop: 24 }}>
        {actionLabel}
      </button>
    </div>
  );
}
