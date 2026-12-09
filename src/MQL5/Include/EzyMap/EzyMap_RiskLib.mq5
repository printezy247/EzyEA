//+------------------------------------------------------------------+
//|                                             EzyMap_RiskLib.mq5   |
//|                                                                    |
//| Generic risk & position-sizing include for MT5 EAs. Borrows the    |
//| margin-aware lot-calc pattern from EarnForex/PositionSizer         |
//| (researched repo #5) — Apache-2.0 pattern, re-implemented here.    |
//|                                                                    |
//| Usage in your EA:                                                  |
//|   #include <EzyMap/RiskLib.mq5>                                    |
//|   EzyRiskCalculator risk;                                          |
//|   double lots = risk.CalcLotsForRiskPct(accountBalance, riskPct,   |
//|                                          entryPrice, stopPrice);   |
//+------------------------------------------------------------------+
#property copyright "EzyMap"
#property version   "1.0.0"
#property strict

#include <Trade\Trade.mqh>

class EzyRiskCalculator
   {
   public:
      // Calculate lots so that a stop-out risks exactly riskPct of equity.
      // Returns 0.0 if stop distance is zero or symbol info unavailable.
      double CalcLotsForRiskPct(double equity, double riskPct,
                                double entryPrice, double stopPrice,
                                string symbol=_Symbol)
         {
         double riskMoney = equity * riskPct / 100.0;
         double stopDist = MathAbs(entryPrice - stopPrice);
         if(stopDist <= 0 || !SymbolSelect(symbol, true))
            return 0.0;

         double tickValue = SymbolInfoDouble(symbol, SYMBOL_TRADE_TICK_VALUE);
         double tickSize  = SymbolInfoDouble(symbol, SYMBOL_TRADE_TICK_SIZE);
         double lotStep   = SymbolInfoDouble(symbol, SYMBOL_VOLUME_STEP);
         double minLot    = SymbolInfoDouble(symbol, SYMBOL_VOLUME_MIN);
         double maxLot    = SymbolInfoDouble(symbol, SYMBOL_VOLUME_MAX);
         double digits    = SymbolInfoInteger(symbol, SYMBOL_DIGITS);

         if(tickValue <= 0 || tickSize <= 0 || lotStep <= 0)
            return 0.0;

         // Tick distance in symbol points.
         double tickDist = stopDist / tickSize;
         // Money risked per 1.0 lot at this stop distance.
         double riskPerLot = tickDist * tickValue;

         double lots = 0.0;
         if(riskPerLot > 0)
            lots = riskMoney / riskPerLot;

         // Round down to lot step.
         lots = MathFloor(lots / lotStep) * lotStep;

         // Clamp to [minLot, maxLot].
         if(lots < minLot) lots = minLot;
         if(lots > maxLot) lots = maxLot;

         // Sanity: verify margin is affordable.
         if(!MarginAffordable(symbol, lots, entryPrice))
            lots = minLot;

         return NormalizeDouble(lots, (int)digits);
         }

      // Margin-aware cap: ensure required margin for `lots` does not exceed
      // maxMarginPct of equity.
      double CapLotsByMargin(double equity, double maxMarginPct,
                             double entryPrice, double lots,
                             string symbol=_Symbol)
         {
         double maxMarginMoney = equity * maxMarginPct / 100.0;
         double marginPerLot = SymbolInfoDouble(symbol, SYMBOL_MARGIN_INITIAL);
         if(marginPerLot <= 0) return lots;
         double maxLots = maxMarginMoney / marginPerLot;
         double lotStep = SymbolInfoDouble(symbol, SYMBOL_VOLUME_STEP);
         maxLots = MathFloor(maxLots / lotStep) * lotStep;
         if(lots > maxLots) lots = maxLots;
         double minLot = SymbolInfoDouble(symbol, SYMBOL_VOLUME_MIN);
         if(lots < minLot) lots = minLot;
         return lots;
         }

   private:
      bool MarginAffordable(string symbol, double lots, double price)
         {
         double margin = SymbolInfoDouble(symbol, SYMBOL_MARGIN_INITIAL) * lots;
         return margin > 0 && margin <= AccountInfoDouble(ACCOUNT_EQUITY);
         }
   };

//+------------------------------------------------------------------+
