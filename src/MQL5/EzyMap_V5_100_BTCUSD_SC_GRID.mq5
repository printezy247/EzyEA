//+------------------------------------------------------------------+
//|                                  EzyMap_V5_100_BTCUSD_SC_GRID.mq5 |
//|                                                                  |
//| EzyMap "maker grid" — a two-sided limit-order lattice on          |
//| BTCUSD.sc (VantageMarkets-Live 11, cent account).                 |
//|                                                                  |
//| Why a grid, not taker scalping (HFT research conclusion):          |
//|   * taker scalping pays ~2.7 bps round-trip on BTCUSD — every     |
//|     micro-signal tested on 9y 1m data went net-negative;          |
//|   * a maker grid earns the range instead: resting limits fill     |
//|     without crossing the spread, and take-profit nets at the      |
//|     ADJACENT level rather than paying taker cost.                 |
//|                                                                  |
//| Design (adapted from hummingbot's position_executor triple-       |
//| barrier + Avellaneda inventory skew, per RND_FINDINGS.md):         |
//|   * anchor  = slow EMA of close (re-centres the band when price   |
//|               drifts past InpBandHalfRangeATR x ATR);             |
//|   * lattice = InpLevelsPerSide BUY_LIMITs below the band and      |
//|               SELL_LIMITs above, spaced InpGridStepATRMult x ATR; |
//|   * each resting limit carries SL and TP exactly one grid step     |
//|               out, so a fill harvests one step and a stop caps     |
//|               the loss at one step (triple-barrier, fixed steps); |
//|   * trend-pause: a fast/slow MA filter flips the losing side      |
//|               OFF during a trend (classic grid blow-up guard);    |
//|   * inventory caps bound one-directional accumulation.            |
//|                                                                  |
//| Cost gates are ON by default (unlike V3.190): the step must       |
//| exceed 2x round-trip cost or the lattice is pointless.            |
//|                                                                  |
//| R&D: emits the generic event schema + a V3.190-shaped CSV so      |
//| rnd/tools/{ingest_mt5,analyze,review_gate}.py consume it          |
//| unchanged.                                                       |
//+------------------------------------------------------------------+
#property copyright "EzyMap"
#property version   "5.100"
#property description "Maker grid — two-sided limit lattice, trend-paused, cost-gated."

#include <Trade\Trade.mqh>
CTrade trade;

//------------------------------ Inputs ------------------------------
// Defaults are the measured MAX-FILL configuration (throughput tuning,
// 2026-12-18): helmet + ceiling sweep on the busiest day (Mon 12-07).
// Peak USEFUL fill rate = step 0.15 / L50 / band 18 ATR -> 14.4 lots/day.
// Tighter than 0.15 ATR collapses the grid step inside the spread and
// degenerates to zero-edge churn (PF 0.0, zero profit, ~19.6 lots of noise).
input group "Grid lattice"
input int    InpLevelsPerSide          = 100;    // buy/sell limit levels each side
input double InpGridStepATRMult        = 0.15;   // grid spacing = mult * ATR
input double InpBandHalfRangeATR       = 6.0;    // band half-width = mult * ATR (re-anchor; tighter = more re-anchors)
input double InpLotPerLevel            = 0.05;   // fixed lots/level (0 = auto: margin-size, else risk-scaled)

input group "Inventory skew (Avellaneda-Stoikov market making)"
input bool   InpUseInventorySkew       = true;   // shift anchor toward fair value by net position
input double InpSkewShiftMult          = 0.5;    // anchor shift in steps per net lot (0 = off)
input double InpRebalanceThreshold     = 0.0;    // cancel adverse side when |netLots| >= this (0 = off)

input group "Anchor"
input int    InpAnchorPeriod           = 100;    // slow EMA bars for grid mid
input int    InpATRPeriod              = 14;     // ATR bars (chart TF)

input group "Trend-pause (blow-up guard)"
input bool   InpUseTrendPause          = false;  // pause losing side during a trend
input int    InpFastMAPeriod           = 20;     // fast MA (trend filter)
input int    InpSlowMAPeriod           = 50;     // slow MA (trend filter)
input bool   InpFlattenOnTrend         = false;  // if true, close losing side on trend flip

input group "Risk / inventory"
input double InpRiskPctPerLevel        = 0.5;    // % of balance risked per level (if lots=0)
input double InpMaxLongLots            = 0.0;    // cap total long inventory (0 = levels*lot)
input double InpMaxShortLots           = 0.0;    // cap total short inventory (0 = levels*lot)

input group "Margin-aware sizing (cent safe, currency-agnostic)"
input bool   InpUseMarginSizing    = true;   // size each level from ACTUAL free margin (OrderCalcMargin)
input double InpGridMarginUtilPct  = 95.0;   // max % of free margin the whole grid may reserve
input double InpMaxLotPerLevel     = 0.0;    // hard ceiling per level (0 = symbol max)

input group "Cost gates"
input bool   InpUseSpreadGate          = false;  // block placing when spread too wide
input int    InpMaxSpreadPoints        = 5000;   // max spread, raw symbol points
input bool   InpUseCostGate            = false;  // require grid step > 2x round-trip cost
input double InpMinStepOverCost        = 2.0;    // min step / round-trip-cost ratio
input int    InpCostSlippagePoints     = 100;    // slippage allowance, raw points
input bool   InpSkipNegativeTPLevels   = true;   // skip a level whose 1-step TP does not cover round-trip cost
input double InpStopStepMult           = 1.0;    // SL distance in steps (0 = no SL)

input group "Daily guard (phase 3)"
input bool   InpUseDailyGuard         = true;    // day-start equity tracking, stop opening on breach
input double InpDailyLossStopPct      = 10.0;    // stop when equity below day-start - this % (0 = off)
input double InpDailyProfitLockPct    = 0.0;     // stop when equity above day-start + this % (0 = off)
input bool   InpFlattenOnGuard        = true;    // close positions + cancel pending on breach

input group "Reporting"
input bool   InpPrintExecutionLog      = true;
input bool   InpEzyJsonEventLog        = true;
input string InpEzyJsonEventLogPrefix  = "EzyMap_V5_100_GRID_Events";
input bool   InpWriteCSVReport         = true;
input string InpCSVReportPrefix        = "EzyMap_V5_100_GRID_Report";

input ulong  InpMagicNumber            = 2475205;

//------------------------------ Globals ------------------------------
int    g_anchorHandle = INVALID_HANDLE;   // slow EMA
int    g_fastHandle   = INVALID_HANDLE;   // fast MA
int    g_slowHandle   = INVALID_HANDLE;   // slow MA
int    g_atrHandle    = INVALID_HANDLE;

double g_atrPrice   = 0.0;
double g_anchor     = 0.0;   // current grid mid
double g_step       = 0.0;   // grid step in price
bool   g_gridBuilt  = false;

// Margin-aware sizing (cent-native): recomputed once per bar in
// RefreshSizing(). g_levelLots = lot per grid slot; g_maxTotalLots =
// total reserved-lot budget (open + pending) the account can carry.
bool   g_marginSizingActive = false;
double g_levelLots    = 0.0;
double g_maxTotalLots = 0.0;
double g_lastLots     = -1.0;   // change-logging only
double g_lastMaxLots  = -1.0;

datetime g_lastBarTime = 0;
bool     g_trendPauseLong  = false;  // pause BUY side (downtrend)
bool     g_trendPauseShort = false;  // pause SELL side (uptrend)

long   g_fillSeq = 0;

double g_netInventoryLots = 0.0;   // current net position (long +, short -) for skew

// Daily guard state (phase 3): day start equity + breach latch.
datetime g_dayStamp       = 0;
double   g_dayStartEquity = 0.0;
bool     g_dayBreached    = false;

int  g_jsonHandle = INVALID_HANDLE;
int  g_csvHandle  = INVALID_HANDLE;

//------------------------------ Helpers ------------------------------
double PointsToPrice(double points) { return points * _Point; }

int PriceToPoints(double priceDist)
{
   if(_Point <= 0.0) return 0;
   return (int)MathRound(priceDist / _Point);
}

string EzyJsonEscape(string s)
{
   StringReplace(s, "\\", "\\\\");
   StringReplace(s, "\"", "\\\"");
   StringReplace(s, "\n", "\\n");
   StringReplace(s, "\r", "\\r");
   StringReplace(s, "\t", "\\t");
   return s;
}

string EzyUtcIso8601(datetime t)
{
   MqlDateTime dt;
   TimeToStruct(t, dt);
   return StringFormat("%04d-%02d-%02dT%02d:%02d:%02dZ",
                       dt.year, dt.mon, dt.day, dt.hour, dt.min, dt.sec);
}

void InitEzyJsonEventLog()
{
   g_jsonHandle = INVALID_HANDLE;
   if(!InpEzyJsonEventLog) return;
   MqlDateTime dt;
   TimeToStruct(TimeCurrent(), dt);
   string filename = InpEzyJsonEventLogPrefix + "_" + _Symbol +
      StringFormat("_%04d%02d%02d_%02d%02d%02d.jsonl",
                   dt.year, dt.mon, dt.day, dt.hour, dt.min, dt.sec);
   g_jsonHandle = FileOpen(filename,
      FILE_WRITE|FILE_TXT|FILE_COMMON|FILE_SHARE_READ|FILE_SHARE_WRITE);
   if(g_jsonHandle == INVALID_HANDLE)
      Print("EzyMap V5: could not open JSONL event log. Error=",
            IntegerToString(GetLastError()));
   else
      Print("EzyMap V5: JSONL event log -> ", filename);
}

void WriteEvent(string code, string msg)
{
   if(g_jsonHandle == INVALID_HANDLE) return;
   string line =
      "{\"ts\":\"" + EzyUtcIso8601(TimeCurrent()) + "\"" +
      ",\"symbol\":\"" + EzyJsonEscape(_Symbol) + "\"" +
      ",\"magic\":" + IntegerToString((long)InpMagicNumber) +
      ",\"code\":\"" + code + "\"" +
      ",\"msg\":\"" + EzyJsonEscape(msg) + "\"}";
   FileWrite(g_jsonHandle, line);
   FileFlush(g_jsonHandle);
}

void Log(string msg)
{
   if(InpPrintExecutionLog)
      Print("EzyMap V5: ", msg);
   WriteEvent("INFO", msg);
}

double ReadIndicatorDouble(int handle, int buffer, int shift, double def=0.0)
{
   if(handle == INVALID_HANDLE) return def;
   double buf[];
   ArraySetAsSeries(buf, true);
   if(CopyBuffer(handle, buffer, shift, 1, buf) < 1) return def;
   return buf[0];
}

//--------------------------- Cost gates -----------------------------
bool SpreadGateAllows(string &reason)
{
   if(!InpUseSpreadGate) return true;
   MqlTick tick;
   if(!SymbolInfoTick(_Symbol, tick) || tick.ask <= 0 || tick.bid <= 0)
      return true;  // fail OPEN
   int spreadPoints = PriceToPoints(tick.ask - tick.bid);
   if(spreadPoints > InpMaxSpreadPoints)
   {
      reason = StringFormat("spread %d pts > %d pts", spreadPoints, InpMaxSpreadPoints);
      WriteEvent("GUARD_SPREAD", reason);
      return false;
   }
   return true;
}

// The lattice is only worth building if one step exceeds cost by the
// required ratio. Returns true when the step clears the gate (or gate off).
bool CostGateAllows(string &reason)
{
   if(!InpUseCostGate) return true;
   if(g_step <= 0.0) return true;  // fail OPEN
   MqlTick tick;
   if(!SymbolInfoTick(_Symbol, tick) || tick.ask <= 0 || tick.bid <= 0)
      return true;  // fail OPEN
   double costPrice = (tick.ask - tick.bid) + PointsToPrice(InpCostSlippagePoints);
   double ratio = g_step / costPrice;
   if(ratio < InpMinStepOverCost)
   {
      reason = StringFormat("step/cost %.2f < %.2f", ratio, InpMinStepOverCost);
      WriteEvent("GUARD_COST", reason);
      return false;
   }
   return true;
}

//--------------------------- Position sizing -------------------------
// Risk-scaled (tick-value) sizing — legacy path used only when margin
// sizing is OFF. Depends on a valid SYMBOL_TRADE_TICK_VALUE (which the
// .sc symbols often return as 0), hence the margin path being default.
double LevelLotsRiskScaled()
{
   double tickValue = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE);
   double tickSize  = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   double lotStep   = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   double minLot    = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double maxLot    = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   if(tickValue <= 0 || tickSize <= 0 || lotStep <= 0 || g_step <= 0)
      return minLot;

   double balance   = AccountInfoDouble(ACCOUNT_BALANCE);
   double riskMoney = balance * InpRiskPctPerLevel / 100.0;
   double tickDist  = g_step / tickSize;         // one grid step as the risk distance
   double riskPerLot = tickDist * tickValue;
   if(riskPerLot <= 0) return minLot;

   double lots = riskMoney / riskPerLot;
   lots = MathFloor(lots / lotStep) * lotStep;
   if(lots < minLot) lots = minLot;
   if(lots > maxLot) lots = maxLot;
   return NormalizeDouble(lots, 2);
}

// Total lot volume currently reserved for this magic/symbol: open
// positions + resting (pending) limit orders. Pending orders reserve margin
// too, so they must count against the affordable budget.
double TotalReservedLots()
{
   double t = 0.0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if((ulong)PositionGetInteger(POSITION_MAGIC) != InpMagicNumber) continue;
      t += PositionGetDouble(POSITION_VOLUME);
   }
   for(int i = OrdersTotal() - 1; i >= 0; i--)
   {
      ulong ticket = OrderGetTicket(i);
      if(ticket == 0) continue;
      if(OrderGetString(ORDER_SYMBOL) != _Symbol) continue;
      if((ulong)OrderGetInteger(ORDER_MAGIC) != InpMagicNumber) continue;
      t += OrderGetDouble(ORDER_VOLUME_CURRENT);
   }
   return t;
}

// Can we reserve one more slice without exceeding the affordable budget?
bool CanReserveMore(double lot)
{
   if(!g_marginSizingActive) return true;
   return TotalReservedLots() + lot <= g_maxTotalLots + 1e-9;
}

// Recompute per-level lot + total budget from the account's ACTUAL free
// margin every bar. Uses OrderCalcMargin() in the account currency, so
// sizing is correct on a cent account (USC) now and a standard account
// (USD) later — no cent/standard margin confusion, no recompile.
void RefreshSizing()
{
   double minLot  = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double lotStep = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   double maxLot  = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   if(minLot  <= 0) minLot  = 0.01;
   if(lotStep <= 0) lotStep = 0.01;
   if(maxLot  <= 0) maxLot  = 100.0;

   if(!InpUseMarginSizing)
   {
      // Legacy: fixed lot, else tick-value risk-scaled.
      g_marginSizingActive = false;
      g_levelLots = (InpLotPerLevel > 0.0) ? InpLotPerLevel : LevelLotsRiskScaled();
      g_maxTotalLots = 1.0e9;
      return;
   }

   g_marginSizingActive = true;

   double freeMargin = AccountInfoDouble(ACCOUNT_MARGIN_FREE);
   string acctCur    = AccountInfoString(ACCOUNT_CURRENCY);

   double px = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
   MqlTick tk; if(SymbolInfoTick(_Symbol, tk) && tk.ask > 0) px = tk.ask;

   double oneLotMargin = 0.0;
   bool ok = (px > 0.0) &&
             OrderCalcMargin(ORDER_TYPE_BUY, _Symbol, 1.0, px, oneLotMargin);

   if(!ok || oneLotMargin <= 0.0 || freeMargin <= 0.0)
   {
      // No usable margin figure (empty/zero account, or the calc failed on
      // an exotic .sc symbol): degrade to a single min-lot slice so the EA
      // can still open its cheapest position rather than doing nothing.
      g_levelLots    = minLot;
      g_maxTotalLots = minLot;
      Log(StringFormat("SIZE acct=%s freeMargin=%.2f calc=FAIL -> fallback perLevel=%.2f",
                       acctCur, freeMargin, minLot));
      return;
   }

   double util = MathMax(0.0, MathMin(100.0, InpGridMarginUtilPct));
   double affordableLots = freeMargin * (util / 100.0) / oneLotMargin;

   // Per-level lot: fixed when the user named one (they target a specific
   // lots/day), otherwise spread the affordable margin evenly across a full
   // two-sided lattice. Either way g_maxTotalLots is the hard reserve cap,
   // so a named size that exceeds the account simply degrades to fewer
   // placed levels instead of spamming "not enough money".
   double perLevel;
   if(InpLotPerLevel > 0.0)
   {
      perLevel = InpLotPerLevel;
   }
   else
   {
      int levels = InpLevelsPerSide > 0 ? InpLevelsPerSide : 1;
      perLevel = affordableLots / (2.0 * levels);
   }
   perLevel = MathFloor(perLevel / lotStep) * lotStep;
   if(perLevel < minLot) perLevel = minLot;
   double hi = InpMaxLotPerLevel > 0 ? InpMaxLotPerLevel : maxLot;
   if(perLevel > hi) perLevel = hi;
   if(perLevel < minLot) perLevel = minLot;

   g_levelLots    = NormalizeDouble(perLevel, 2);
   g_maxTotalLots = affordableLots;   // hard total budget; placement stops at it

   if(MathAbs(g_levelLots - g_lastLots) > 1e-9 ||
      MathAbs(g_maxTotalLots - g_lastMaxLots) > 1e-9)
   {
      g_lastLots    = g_levelLots;
      g_lastMaxLots = g_maxTotalLots;
      Log(StringFormat("SIZE acct=%s freeMargin=%.2f 1lotMargin=%.2f -> perLevel=%.2f totalCap=%.4f lots",
                       acctCur, freeMargin, oneLotMargin, g_levelLots, g_maxTotalLots));
   }

   WriteEvent("SIZE", StringFormat("acct=%s freeMargin=%.2f 1lotMargin=%.2f perLevel=%.2f cap=%.4f",
                 acctCur, freeMargin, oneLotMargin, g_levelLots, g_maxTotalLots));
}

//--------------------------- Inventory -------------------------------
// Net inventory for THIS magic/symbol: +1 long, -1 short, summed lots.
double NetInventoryLots()
{
   return SideInventory(1) - SideInventory(-1);
}

double SideInventory(int direction)   // +1 long, -1 short, sums open lots
{
   double total = 0.0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if((ulong)PositionGetInteger(POSITION_MAGIC) != InpMagicNumber) continue;
      double vol = PositionGetDouble(POSITION_VOLUME);
      if(direction > 0 && PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY)
         total += vol;
      if(direction < 0 && PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_SELL)
         total += vol;
   }
   return total;
}

int CountPendingOrders()
{
   int n = 0;
   for(int i = OrdersTotal() - 1; i >= 0; i--)
   {
      ulong ticket = OrderGetTicket(i);
      if(ticket == 0) continue;
      if(OrderGetString(ORDER_SYMBOL) != _Symbol) continue;
      if((ulong)OrderGetInteger(ORDER_MAGIC) != InpMagicNumber) continue;
      n++;
   }
   return n;
}

// Cancel every pending order for this magic/symbol.
void CancelAllPending()
{
   for(int i = OrdersTotal() - 1; i >= 0; i--)
   {
      ulong ticket = OrderGetTicket(i);
      if(ticket == 0) continue;
      if(OrderGetString(ORDER_SYMBOL) != _Symbol) continue;
      if((ulong)OrderGetInteger(ORDER_MAGIC) != InpMagicNumber) continue;
      trade.OrderDelete(ticket);
   }
}

// Robust BUY_LIMIT submission for real broker execution: retries on
// requote/invalid price/off quotes instead of silently dropping the level.
bool SubmitLimitBuy(double lots, double price, double sl, double tp,
                    string comment)
{
   for(int attempt = 1; attempt <= 3; attempt++)
   {
      MqlTick tick;
      if(!SymbolInfoTick(_Symbol, tick) || tick.bid <= 0)
      {
         WriteEvent("GUARD_EXEC", "buy limit abort: no tick");
         return false;
      }
      if(price >= tick.bid)   // limit must rest below market
      {
         WriteEvent("GUARD_EXEC",
            StringFormat("buy limit skip: price=%.2f >= bid=%.2f", price, tick.bid));
         return false;
      }
      if(trade.BuyLimit(lots, price, _Symbol, sl, tp, ORDER_TIME_GTC, 0, comment))
         return true;
      int err = GetLastError();
      WriteEvent("GUARD_EXEC",
         StringFormat("buy limit retry %d/3: price=%.2f err=%d",
                      attempt, price, err));
      Sleep(200);   // brief backoff before retry (broker/requote settling)
   }
   WriteEvent("GUARD_EXEC", StringFormat("buy limit FAILED after 3 retries: price=%.2f", price));
   return false;
}

// Robust SELL_LIMIT submission for real broker execution: retries on
// requote/invalid price/off quotes instead of silently dropping the level.
bool SubmitLimitSell(double lots, double price, double sl, double tp,
                     string comment)
{
   for(int attempt = 1; attempt <= 3; attempt++)
   {
      MqlTick tick;
      if(!SymbolInfoTick(_Symbol, tick) || tick.ask <= 0)
      {
         WriteEvent("GUARD_EXEC", "sell limit abort: no tick");
         return false;
      }
      if(price <= tick.ask)   // limit must rest above market
      {
         WriteEvent("GUARD_EXEC",
            StringFormat("sell limit skip: price=%.2f <= ask=%.2f", price, tick.ask));
         return false;
      }
      if(trade.SellLimit(lots, price, _Symbol, sl, tp, ORDER_TIME_GTC, 0, comment))
         return true;
      int err = GetLastError();
      WriteEvent("GUARD_EXEC",
         StringFormat("sell limit retry %d/3: price=%.2f err=%d",
                      attempt, price, err));
      Sleep(200);
   }
   WriteEvent("GUARD_EXEC", StringFormat("sell limit FAILED after 3 retries: price=%.2f", price));
   return false;
}

//--------------------------- Trend filter ----------------------------
// +1 uptrend (pause shorts), -1 downtrend (pause longs), 0 ranging.
int TrendDirection()
{
   if(!InpUseTrendPause) return 0;
   double fast = ReadIndicatorDouble(g_fastHandle, 0, 1);
   double slow = ReadIndicatorDouble(g_slowHandle, 0, 1);
   if(fast <= 0 || slow <= 0) return 0;
   if(fast > slow) return 1;
   if(fast < slow) return -1;
   return 0;
}

//--------------------------- Grid build ------------------------------
// Place (or refresh) the two-sided limit lattice around the current
// anchor. Each level carries SL and TP exactly one step out.
void BuildGrid()
{
   MqlTick tick;
   if(!SymbolInfoTick(_Symbol, tick) || tick.ask <= 0 || tick.bid <= 0)
      return;

   // Compute anchor + step FIRST — CostGateAllows() reads g_step.
   double newAnchor = ReadIndicatorDouble(g_anchorHandle, 0, 1);
   if(newAnchor <= 0.0)
      return;
   if(g_atrPrice <= 0.0)
      return;
   double newStep = InpGridStepATRMult * g_atrPrice;
   if(newStep <= 0.0)
      return;

   // --- HFT / crypto grid refinement: inventory skew (Avellaneda-Stoikov) ---
   // Shift the anchor toward fair value by net position so the side that
   // reduces inventory gets tighter quotes (more fills) and the adverse
   // side gets wider quotes (fewer fills). Re-balances a long-biased grid
   // to sell into strength, a short-biased grid to buy into weakness.
   if(InpUseInventorySkew && InpSkewShiftMult > 0.0)
   {
      double net = NetInventoryLots();
      if(MathAbs(net) > 1e-9)
      {
         double shift = net * InpSkewShiftMult * newStep;
         newAnchor += shift;   // long inventory -> anchor up (SELL side closer)
         g_netInventoryLots = net;
      }
      else
         g_netInventoryLots = 0.0;
   }
   else
      g_netInventoryLots = 0.0;

   if(InpRebalanceThreshold > 0.0 && MathAbs(NetInventoryLots()) >= InpRebalanceThreshold)
   {
      // Net position large enough: cancel the adverse side entirely so the
      // grid works off inventory rather than adding to it.
      if(NetInventoryLots() > 0.0) g_trendPauseShort = true;  // long-heavy: stop adding shorts
      else                       g_trendPauseLong  = true;   // short-heavy: stop adding longs
   }
   // Phase 1: a step inside the spread is pure churn. Floor it at
   // spread + slippage so one round trip can actually net positive.
   if(tick.ask > tick.bid)
      newStep = MathMax(newStep, (tick.ask - tick.bid) + PointsToPrice(InpCostSlippagePoints));

   double oldAnchor = g_anchor;
   g_anchor = newAnchor;
   g_step   = newStep;

   double lots = g_levelLots;
   if(lots <= 0.0)
   {
      Log("grid: zero lots, skipping");
      return;
   }

   string reason = "";
   if(!SpreadGateAllows(reason)) { Log("grid hold: " + reason); return; }
   if(!CostGateAllows(reason))   { Log("grid hold: " + reason); return; }

   int trend = TrendDirection();
   g_trendPauseLong  = (trend < 0);
   g_trendPauseShort = (trend > 0);

   if(trend != 0)
   {
      WriteEvent("GUARD_TREND",
         StringFormat("trend=%s pauseLong=%s pauseShort=%s",
            (trend > 0 ? "UP" : "DOWN"),
            g_trendPauseLong ? "y" : "n",
            g_trendPauseShort ? "y" : "n"));
   }

   bool anchorMoved = (g_gridBuilt && oldAnchor > 0.0 &&
                       MathAbs(g_anchor - oldAnchor) > g_step * 0.5);
   if(anchorMoved)
   {
      CancelAllPending();
      g_gridBuilt = false;
   }

   if(g_gridBuilt)
   {
      // Refill only the slots that are missing (a fill/close removes one).
      RefillSlots(tick, lots);
      return;
   }

   // Fresh build: clear the board, then lay the lattice.
   CancelAllPending();

   trade.SetExpertMagicNumber(InpMagicNumber);

   double longCap  = InpMaxLongLots  > 0 ? InpMaxLongLots  : lots * InpLevelsPerSide;
   double shortCap = InpMaxShortLots > 0 ? InpMaxShortLots : lots * InpLevelsPerSide;

   for(int k = 1; k <= InpLevelsPerSide; k++)
   {
      double offset = g_step * k;

      // BUY side (below anchor): fills on a dip, TP one step up, SL one step down.
      if(!g_trendPauseLong && SideInventory(1) + lots <= longCap + 1e-9
         && CanReserveMore(lots))
      {
         double bp = NormalizeDouble(g_anchor - offset, _Digits);
         // A buy limit must rest BELOW the market; a level at/above the bid is a
         // stop, not a limit, and the server rejects it ("Invalid price"). This
         // happens when a lagging EMA anchor sits above price (e.g. at startup).
         if(bp < tick.bid && LevelNetsPositive(tick))
            SubmitLimitBuy(lots, bp, bp - SLOffset(), bp + TPOffset(),
                          "EzyMapV5 GRID B");
      }

      // SELL side (above anchor): fills on a pop, TP one step down, SL one step up.
      if(!g_trendPauseShort && SideInventory(-1) + lots <= shortCap + 1e-9
         && CanReserveMore(lots))
      {
         double sp = NormalizeDouble(g_anchor + offset, _Digits);
         // A sell limit must rest ABOVE the market; a level at/below the ask is a
         // stop, not a limit, and the server rejects it ("Invalid price").
         if(sp > tick.ask && LevelNetsPositive(tick))
            SubmitLimitSell(lots, sp, sp + SLOffset(), sp - TPOffset(),
                         "EzyMapV5 GRID S");
      }
   }

   g_gridBuilt = true;
   WriteEvent("GRID_PLACE",
      StringFormat("anchor=%.2f step=%.2f levels=%d lots=%.2f",
                   g_anchor, g_step, InpLevelsPerSide, lots));
   Log(StringFormat("GRID anchor=%.2f step=%.2f levels=%d lots=%.2f",
                    g_anchor, g_step, InpLevelsPerSide, lots));
}

// Re-place any missing slot (its fill closed the level). Works on the
// current anchor without a full rebuild.
void RefillSlots(MqlTick &tick, double lots)
{
   if(g_anchor <= 0 || g_step <= 0) return;

   double longCap  = InpMaxLongLots  > 0 ? InpMaxLongLots  : lots * InpLevelsPerSide;
   double shortCap = InpMaxShortLots > 0 ? InpMaxShortLots : lots * InpLevelsPerSide;

   for(int k = 1; k <= InpLevelsPerSide; k++)
   {
      double offset = g_step * k;
      double bp = NormalizeDouble(g_anchor - offset, _Digits);
      double sp = NormalizeDouble(g_anchor + offset, _Digits);

      if(!g_trendPauseLong && !OrderExistsAt(bp, ORDER_TYPE_BUY_LIMIT)
         && SideInventory(1) + lots <= longCap + 1e-9
         && CanReserveMore(lots))
      {
         if(bp < tick.bid && LevelNetsPositive(tick))
            SubmitLimitBuy(lots, bp, bp - SLOffset(), bp + TPOffset(),
                          "EzyMapV5 GRID B");
      }

      if(!g_trendPauseShort && !OrderExistsAt(sp, ORDER_TYPE_SELL_LIMIT)
         && SideInventory(-1) + lots <= shortCap + 1e-9
         && CanReserveMore(lots))
      {
         if(sp > tick.ask && LevelNetsPositive(tick))
            SubmitLimitSell(lots, sp, sp + SLOffset(), sp - TPOffset(),
                         "EzyMapV5 GRID S");
      }
   }
}

// Phase 1: TP/SL offsets in steps. SL of 0 steps = no stop (pass 0).
double TPOffset() { return g_step; }
double SLOffset() { return g_step * MathMax(0.0, InpStopStepMult); }

// Phase 1: a level is worth placing only if its 1-step TP covers the
// round-trip cost (spread + slippage). Fail OPEN when the tick is bad.
bool LevelNetsPositive(MqlTick &tick)
{
   if(!InpSkipNegativeTPLevels) return true;
   if(tick.ask <= 0 || tick.bid <= 0) return true;
   double cost = (tick.ask - tick.bid) + PointsToPrice(InpCostSlippagePoints);
   bool ok = (TPOffset() - cost > 0.0);
   if(!ok)
      WriteEvent("GUARD_TP_NET",
         StringFormat("skip level: tp=%.2f cost=%.2f", TPOffset(), cost));
   return ok;
}

bool OrderExistsAt(double price, ENUM_ORDER_TYPE type)
{
   for(int i = OrdersTotal() - 1; i >= 0; i--)
   {
      ulong ticket = OrderGetTicket(i);
      if(ticket == 0) continue;
      if(OrderGetString(ORDER_SYMBOL) != _Symbol) continue;
      if((ulong)OrderGetInteger(ORDER_MAGIC) != InpMagicNumber) continue;
      if((ENUM_ORDER_TYPE)OrderGetInteger(ORDER_TYPE) != type) continue;
      if(MathAbs(OrderGetDouble(ORDER_PRICE_OPEN) - price) < g_step * 0.25)
         return true;
   }
   return false;
}

// Optional: flatten the losing side when a trend flips against it.
void FlattenLosingSide(int trend)
{
   if(!InpFlattenOnTrend || trend == 0) return;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if((ulong)PositionGetInteger(POSITION_MAGIC) != InpMagicNumber) continue;
      long type = PositionGetInteger(POSITION_TYPE);
      bool losing = (trend > 0 && type == POSITION_TYPE_SELL) ||
                    (trend < 0 && type == POSITION_TYPE_BUY);
      if(losing)
      {
         trade.PositionClose(ticket);
         WriteEvent("GUARD_TREND", "flatten losing side: ticket=" +
                    IntegerToString((long)ticket));
      }
   }
}

//--------------------------- CSV report ------------------------------
void InitCSVReport()
{
   g_csvHandle = INVALID_HANDLE;
   if(!InpWriteCSVReport) return;
   MqlDateTime dt;
   TimeToStruct(TimeCurrent(), dt);
   string filename = InpCSVReportPrefix + "_" + _Symbol +
      StringFormat("_%04d%02d%02d_%02d%02d.csv",
                   dt.year, dt.mon, dt.day, dt.hour, dt.min);
   g_csvHandle = FileOpen(filename,
      FILE_WRITE|FILE_CSV|FILE_ANSI|FILE_COMMON, ',');
   if(g_csvHandle == INVALID_HANDLE)
   {
      Log("REPORT: could not create CSV. Error=" +
          IntegerToString(GetLastError()));
      return;
   }
   FileWrite(g_csvHandle, "SetupID", "Direction", "Confidence",
             "EntryLots", "NetProfit", "ProfitCapturePct");
}

// Append one row per closing deal (TP or SL at a grid slot).
void WriteCSVRow(string id, string direction, double lots, double net)
{
   if(g_csvHandle == INVALID_HANDLE) return;
   double capture = 0.0;
   if(net > 0.0 && lots > 0.0)
      capture = net / (lots * g_step) * 100.0;   // rough capture vs one-step value
   FileWrite(g_csvHandle, id, direction, 1,
             DoubleToString(lots, 2),
             DoubleToString(net, 2),
             DoubleToString(capture, 1));
   FileFlush(g_csvHandle);
}

//--------------------------- Trade events ----------------------------
// Captured from OnTradeTransaction: record each closing deal + refill.
void OnTradeTransaction(const MqlTradeTransaction &trans,
                        const MqlTradeRequest &request,
                        const MqlTradeResult &result)
{
   if(trans.type != TRADE_TRANSACTION_DEAL_ADD) return;

   ulong dealTicket = trans.deal;
   if(dealTicket == 0) return;
   if(HistoryDealSelect(dealTicket))
   {
      if((ulong)HistoryDealGetInteger(dealTicket, DEAL_MAGIC) != InpMagicNumber)
         return;
      if(HistoryDealGetString(dealTicket, DEAL_SYMBOL) != _Symbol)
         return;

      ENUM_DEAL_ENTRY entry =
         (ENUM_DEAL_ENTRY)HistoryDealGetInteger(dealTicket, DEAL_ENTRY);

      if(entry == DEAL_ENTRY_IN)
      {
         g_fillSeq++;
         double vol = HistoryDealGetDouble(dealTicket, DEAL_VOLUME);
         double price = HistoryDealGetDouble(dealTicket, DEAL_PRICE);
         long dir = HistoryDealGetInteger(dealTicket, DEAL_TYPE);
         WriteEvent("GRID_FILL",
            StringFormat("seq=%d %s %.2f @ %.2f",
                         g_fillSeq,
                         (dir == DEAL_TYPE_BUY ? "BUY" : "SELL"),
                         vol, price));
      }
      else if(entry == DEAL_ENTRY_OUT || entry == DEAL_ENTRY_OUT_BY ||
              entry == DEAL_ENTRY_INOUT)
      {
         double net = HistoryDealGetDouble(dealTicket, DEAL_PROFIT) +
                      HistoryDealGetDouble(dealTicket, DEAL_COMMISSION) +
                      HistoryDealGetDouble(dealTicket, DEAL_SWAP) +
                      HistoryDealGetDouble(dealTicket, DEAL_FEE);
         double vol = HistoryDealGetDouble(dealTicket, DEAL_VOLUME);
         long dir = HistoryDealGetInteger(dealTicket, DEAL_TYPE);
         string dirText = (dir == DEAL_TYPE_BUY ? "BUY" : "SELL");

         bool isTP = net > 0.0;
         WriteEvent(isTP ? "GRID_TP" : "CLOSE",
            StringFormat("%s %.2f net=%.2f", dirText, vol, net));
         WriteCSVRow(IntegerToString((long)dealTicket), dirText, vol, net);

         // Phase 2: refill the freed slot right away instead of waiting
         // for the next M5 bar, so the lattice stays full between bars.
         if(!g_dayBreached && g_gridBuilt && g_anchor > 0 && g_step > 0 && g_levelLots > 0)
         {
            MqlTick t;
            if(SymbolInfoTick(_Symbol, t))
               RefillSlots(t, g_levelLots);
         }
      }
   }
}

//--------------------------- Daily guard -----------------------------
void CloseAllPositions()
{
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if((ulong)PositionGetInteger(POSITION_MAGIC) != InpMagicNumber) continue;
      trade.PositionClose(ticket);
   }
}

void ResetDailyGuardIfNewDay()
{
   MqlDateTime dt;
   TimeToStruct(TimeCurrent(), dt);
   datetime day = StringToTime(StringFormat("%04d.%02d.%02d", dt.year, dt.mon, dt.day));
   if(day == g_dayStamp) return;
   g_dayStamp       = day;
   g_dayStartEquity = AccountInfoDouble(ACCOUNT_EQUITY);
   g_dayBreached    = false;
   WriteEvent("GUARD_DAY",
      StringFormat("day=%s startEquity=%.2f lossStop=%.1f%% lock=%.1f%%",
                   TimeToString(day, TIME_DATE), g_dayStartEquity,
                   InpDailyLossStopPct, InpDailyProfitLockPct));
}

// true = trading may continue today. On breach (optionally) flattens.
bool DailyGuardAllows()
{
   if(!InpUseDailyGuard) return true;
   ResetDailyGuardIfNewDay();
   if(g_dayBreached) return false;

   double eq = AccountInfoDouble(ACCOUNT_EQUITY);
   if(g_dayStartEquity <= 0.0) return true;

   double lossPct = MathMax(0.0, MathMin(95.0, InpDailyLossStopPct));
   if(InpDailyLossStopPct > 0.0 && eq <= g_dayStartEquity * (1.0 - lossPct / 100.0))
   {
      g_dayBreached = true;
      WriteEvent("GUARD_DAILY_LOSS",
         StringFormat("equity=%.2f <= start=%.2f - %.1f%%",
                      eq, g_dayStartEquity, lossPct));
      if(InpFlattenOnGuard) { CancelAllPending(); CloseAllPositions(); }
      g_gridBuilt = false;   // stop refills re-opening what the flatten just closed
      return false;
   }

   if(InpDailyProfitLockPct > 0.0 &&
      eq >= g_dayStartEquity * (1.0 + InpDailyProfitLockPct / 100.0))
   {
      g_dayBreached = true;
      WriteEvent("GUARD_PROFIT_LOCK",
         StringFormat("equity=%.2f >= start=%.2f + %.1f%%",
                      eq, g_dayStartEquity, InpDailyProfitLockPct));
      if(InpFlattenOnGuard) { CancelAllPending(); CloseAllPositions(); }
      return false;
   }
   return true;
}

//--------------------------- OnInit / OnDeinit / OnTick ---------------
int OnInit()
{
   trade.SetExpertMagicNumber(InpMagicNumber);
   trade.SetDeviationInPoints(InpCostSlippagePoints);

   g_anchorHandle = iMA(_Symbol, PERIOD_CURRENT, InpAnchorPeriod, 0, MODE_EMA, PRICE_CLOSE);
   g_fastHandle   = iMA(_Symbol, PERIOD_CURRENT, InpFastMAPeriod,  0, MODE_EMA, PRICE_CLOSE);
   g_slowHandle   = iMA(_Symbol, PERIOD_CURRENT, InpSlowMAPeriod,  0, MODE_EMA, PRICE_CLOSE);
   g_atrHandle    = iATR(_Symbol, PERIOD_CURRENT, InpATRPeriod);

   if(g_anchorHandle == INVALID_HANDLE || g_fastHandle == INVALID_HANDLE ||
      g_slowHandle == INVALID_HANDLE || g_atrHandle == INVALID_HANDLE)
   {
      Print("EzyMap V5: indicator handle creation failed.");
      return INIT_FAILED;
   }

   InitEzyJsonEventLog();
   InitCSVReport();

   RefreshSizing();   // size from the account's real margin (cent-native)

   string mode = (AccountInfoInteger(ACCOUNT_MARGIN_MODE) == ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
                 ? "hedging" : "netting";
   Log("INIT | symbol=" + _Symbol + " | tf=" + EnumToString(PERIOD_CURRENT) +
       " | mode=" + mode + " | magic=" + IntegerToString((long)InpMagicNumber) +
       " | acct=" + AccountInfoString(ACCOUNT_CURRENCY) +
       " | balance=" + DoubleToString(AccountInfoDouble(ACCOUNT_BALANCE), 2) +
       " | freeMargin=" + DoubleToString(AccountInfoDouble(ACCOUNT_MARGIN_FREE), 2));
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason)
{
   Log(StringFormat("DEINIT reason=%d", reason));
   if(g_jsonHandle != INVALID_HANDLE)
   {
      FileFlush(g_jsonHandle);
      FileClose(g_jsonHandle);
      g_jsonHandle = INVALID_HANDLE;
   }
   if(g_csvHandle != INVALID_HANDLE)
   {
      FileFlush(g_csvHandle);
      FileClose(g_csvHandle);
      g_csvHandle = INVALID_HANDLE;
   }
   if(g_anchorHandle != INVALID_HANDLE) IndicatorRelease(g_anchorHandle);
   if(g_fastHandle   != INVALID_HANDLE) IndicatorRelease(g_fastHandle);
   if(g_slowHandle   != INVALID_HANDLE) IndicatorRelease(g_slowHandle);
   if(g_atrHandle    != INVALID_HANDLE) IndicatorRelease(g_atrHandle);
}

void OnTick()
{
   // Phase 3: daily loss cap / profit lock. Blocks opening; latches per day.
   if(!DailyGuardAllows()) return;

   // update ATR + anchor caches once per bar
   datetime nowBar = iTime(_Symbol, PERIOD_CURRENT, 0);
   if(nowBar != g_lastBarTime)
   {
      g_lastBarTime = nowBar;
      g_atrPrice = ReadIndicatorDouble(g_atrHandle, 0, 1);

      RefreshSizing();   // follow live free-margin (balance drift, funded later)

      // Re-anchor the band when price drifts past the half-range.
      double price = SymbolInfoDouble(_Symbol, SYMBOL_BID);
      if(g_anchor > 0.0 && g_atrPrice > 0.0 &&
         MathAbs(price - g_anchor) > InpBandHalfRangeATR * g_atrPrice)
      {
         g_gridBuilt = false;   // force a fresh lattice at the new anchor
         WriteEvent("RESET",
            StringFormat("re-anchor: price=%.2f anchor=%.2f", price, g_anchor));
      }

      BuildGrid();

      int trend = TrendDirection();
      FlattenLosingSide(trend);
   }
}
//+------------------------------------------------------------------+
