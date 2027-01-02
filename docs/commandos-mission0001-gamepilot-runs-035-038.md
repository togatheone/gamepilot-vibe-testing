# Commandos mission 0001 GamePilot runs 035–038

These live attempts used isolated Ruzu emulator profiles and the opt-in native SDL/telemetry bridge. They do not verify Nintendo Switch hardware behavior.

## Run 035

- Started from a clean mission-selection profile and captured CAMION. CONDUC drove it to the extraction area, and DEPOSITO completed.
- ARTIFIC reached the truck dock by BALSA but died while the ferry cleared the truck for boarding. The policy left him exposed during a long retreat.
- This established a complete objective sequence through DEPOSITO, but not a mission win.

## Run 036

- CAMION was captured and the bomb cursor/plant input sequence was issued.
- ARTIFIC was exposed near DEPOSITO and died before the objective completed. The trace showed the ferry leaving while ARTIFIC was still on foot.
- The policy was changed to board ARTIFIC back onto BALSA after the planting animation.

## Run 037

- With the previous landing point, CONDUC chased the moving truck but remained 115 units from the driver-seat entry, outside the port's 82-unit boarding radius.
- CONDUC died before capture. This motivated moving the ferry's intercept landing point forward along the truck route.

## Run 038

- The forward landing point let CONDUC board CAMION with 70 HP.
- CAMION took heavy hostile fire while stopped at the first route order. The repeated order dismounted CONDUC, and the truck was destroyed before leaving the area.
- Mission failed before the DEPOSITO phase.

## Current validation

- The local GamePilot suite passes 47 tests.
- The new ferry return and intercept-point changes are covered by unit tests. Full mission completion remains unverified.
- Live evidence shows the current weak point is now survivability and immediate truck movement after capture, followed by ARTIFIC's safe escape.

