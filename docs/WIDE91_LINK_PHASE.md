# wide.91 Mac HUD Link phase preview

配合 C4 三個 Test 分支的 trafficSignal experimentalPhaseRaw @21 / experimentalPhaseDeadlineMonoTimeNanos @22。
以既有 protocol3 HUD overlays 為底，另提供 scripts/apply_link_phase_preview.py；停用 Jetlink 後執行，固定 helper HEAD，不符合 anchor 即停止。保留中性倒數，僅加 MAP? G/R 註記；原生號誌與控車不變。主機時鐘換算另扣 250ms。尚未在實際 helper 套用測試，未發行或自動安裝。可 --rollback。