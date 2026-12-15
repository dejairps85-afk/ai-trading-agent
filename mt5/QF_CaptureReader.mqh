//+------------------------------------------------------------------+
//| QF_CaptureReader.mqh                                             |
//| Leitor de captura verificada p/ replay offline (Chat 7749773368).|
//| Somente leitura: nenhuma funcao de ordem. Nao e EA concorrente:  |
//| o EA do Galego chama em OnInit/mode math calculations ou com     |
//| ativador de data ja aceita, SEM usar ticks do ativador como      |
//| fonte. Rotulo: replay de captura real offline, NAO backtest      |
//| nativo de fluxo.                                                 |
//|                                                                  |
//| Formato: scripts/qf_mt5_capture_serializer.py (qf-capture-v1).   |
//| Arquivo em MQL5/Files (ou Tester/Files no Testador). Preserva    |
//| ordem/multiplicidades/flags brutas; regressao de time_msc por    |
//| simbolo, contagem ou volume divergente do cabecalho reprovam.     |
//| Ingere causalmente em QFCausalFeatures (QF_CausalFeatures.mqh    |
//| deve ser incluido ANTES deste arquivo).                          |
//|                                                                  |
//| Emissao incremental (Chat 7749973265): QF_EmitAllVectors pos-   |
//| ingestao NAO comprova disponibilidade temporal.                  |
//| QF_ReadCaptureIncremental emite cada bin SOMENTE apos o          |
//| fechamento observado nas DUAS pernas (watermarks mini/cheio      |
//| >= k+10), com relogio virtual rotulado (segundo de sessao do     |
//| tick gatilho; replay, nao relogio de parede). Sem flush no fim:  |
//| bin sem fechamento nas duas pernas fica pendente e contado.      |
//| Tick tardio que mutaria bin ja emitido reprova a leitura.        |
//+------------------------------------------------------------------+
#property strict

struct QFCaptureStats {
   long   rows[2];
   long   volume_sum[2];
   long   rows_unknown_flags[2];
   long   first_time_msc[2];
   long   last_time_msc[2];
   long   regressions;
   long   parse_errors;
   long   shift_seconds;
   long   session_day;
   string capture_pin;
   string label;
};

string QF_HeaderValue(const string line, const string key) {
   string prefix = "#" + key + "=";
   if(StringFind(line, prefix) != 0) return "";
   return StringSubstr(line, StringLen(prefix));
}

// Le o arquivo serializado e ingere tick a tick, na ordem do arquivo
// (intercalacao causal do serializador). expected_pin vazio = sem
// conferencia externa; preenchido, divergencia reprova (fail-closed).
bool QF_ReadCapture(const string filename, QFCausalFeatures &features,
                    QFCaptureStats &stats, const string expected_pin) {
   for(int r = 0; r < 2; r++) {
      stats.rows[r] = 0; stats.volume_sum[r] = 0;
      stats.rows_unknown_flags[r] = 0;
      stats.first_time_msc[r] = 0; stats.last_time_msc[r] = 0;
   }
   stats.regressions = 0; stats.parse_errors = 0;
   stats.shift_seconds = 0; stats.session_day = 0;
   stats.capture_pin = ""; stats.label = "";
   long header_rows[2]; header_rows[0] = -1; header_rows[1] = -1;
   long header_volume[2]; header_volume[0] = -1; header_volume[1] = -1;
   bool seen_schema = false, seen_shift = false, seen_day = false;

   int handle = FileOpen(filename, FILE_READ | FILE_TXT | FILE_ANSI);
   if(handle == INVALID_HANDLE) return false;
   while(!FileIsEnding(handle)) {
      string line = FileReadString(handle);
      if(StringLen(line) == 0) continue;
      if(StringGetCharacter(line, 0) == '#') {
         if(line == "#qf-capture-v1") seen_schema = true;
         string v;
         v = QF_HeaderValue(line, "label");
         if(v != "") stats.label = v;
         v = QF_HeaderValue(line, "capture_pin");
         if(v != "") stats.capture_pin = v;
         v = QF_HeaderValue(line, "shift_seconds");
         if(v != "") { stats.shift_seconds = StringToInteger(v); seen_shift = true; }
         v = QF_HeaderValue(line, "session_day");
         if(v != "") { stats.session_day = StringToInteger(v); seen_day = true; }
         v = QF_HeaderValue(line, "mini_rows");
         if(v != "") header_rows[QF_MINI] = StringToInteger(v);
         v = QF_HeaderValue(line, "full_rows");
         if(v != "") header_rows[QF_FULL] = StringToInteger(v);
         v = QF_HeaderValue(line, "mini_volume");
         if(v != "") header_volume[QF_MINI] = StringToInteger(v);
         v = QF_HeaderValue(line, "full_volume");
         if(v != "") header_volume[QF_FULL] = StringToInteger(v);
         continue;
      }
      if(StringFind(line, "role,") == 0) continue;
      string p[];
      int n = StringSplit(line, ',', p);
      if(n != 10) { stats.parse_errors++; continue; }
      int role = (p[0] == "mini") ? QF_MINI
               : (p[0] == "full") ? QF_FULL : -1;
      if(role < 0) { stats.parse_errors++; continue; }
      long time_    = StringToInteger(p[2]);
      long time_msc = StringToInteger(p[3]);
      double bid    = StringToDouble(p[4]);
      double ask    = StringToDouble(p[5]);
      double last   = StringToDouble(p[6]);
      long volume   = StringToInteger(p[7]);
      double volume_real = StringToDouble(p[8]);
      long flags    = StringToInteger(p[9]);
      if(stats.rows[role] > 0 && time_msc < stats.last_time_msc[role])
         stats.regressions++;          // ordem nao reordenada aqui
      if(stats.rows[role] == 0) stats.first_time_msc[role] = time_msc;
      stats.last_time_msc[role] = time_msc;
      stats.rows[role]++;
      stats.volume_sum[role] += volume;
      if((flags & ~QF_KNOWN_MASK) != 0) stats.rows_unknown_flags[role]++;
      features.Ingest(role, time_, bid, ask, last, volume, time_msc,
                      flags, volume_real, stats.shift_seconds,
                      stats.session_day);
   }
   FileClose(handle);
   if(!seen_schema || !seen_shift || !seen_day) return false;
   if(stats.label != "replay_captura_real_offline_nao_backtest_nativo")
      return false;
   if(expected_pin != "" && expected_pin != stats.capture_pin)
      return false;
   if(stats.parse_errors > 0 || stats.regressions > 0) return false;
   for(int r = 0; r < 2; r++) {
      if(header_rows[r] < 0 || header_rows[r] != stats.rows[r])
         return false;
      if(header_volume[r] < 0 || header_volume[r] != stats.volume_sum[r])
         return false;
   }
   return true;
}

// Linhas p/ comparador Python (igualdade exata vs manifesto):
// capture,role,rows,volume_sum,rows_unknown_flags,first_time_msc,
// last_time_msc,regressions,parse_errors
string QF_FormatCaptureStats(const QFCaptureStats &stats) {
   string out = "";
   for(int r = 0; r < 2; r++) {
      out += "capture," + ((r == QF_MINI) ? "mini" : "full") + "," +
             IntegerToString(stats.rows[r]) + "," +
             IntegerToString(stats.volume_sum[r]) + "," +
             IntegerToString(stats.rows_unknown_flags[r]) + "," +
             IntegerToString(stats.first_time_msc[r]) + "," +
             IntegerToString(stats.last_time_msc[r]) + "," +
             IntegerToString(stats.regressions) + "," +
             IntegerToString(stats.parse_errors);
      if(r == 0) out += "\n";
   }
   return out;
}

// Linha CSV com meta incremental opcional entre abstain e features:
// k,track,side,abstain[,virtual_clock_sec,watermark_mini_sec,
// watermark_full_sec,incremental_after_bin_close_virtual_clock],f0,...
string QF_FormatVectorMeta(QFCausalFeatures &features, const int k,
                           const string track, const int side,
                           const int abstain, const double &x[],
                           const bool use_meta, const long virtual_clock,
                           const long wm_mini, const long wm_full) {
   if(!use_meta)
      return features.FormatVector(k, track, side, abstain, x);
   string s = IntegerToString(k) + "," + track + "," +
              IntegerToString(side) + "," + IntegerToString(abstain) +
              "," + IntegerToString(virtual_clock) + "," +
              IntegerToString(wm_mini) + "," + IntegerToString(wm_full) +
              ",incremental_after_bin_close_virtual_clock";
   for(int i = 0; i < ArraySize(x); i++)
      s += "," + DoubleToString(x[i], 17);
   return s;
}

// Emite as 5 linhas (observavel 21 + bracos 4/7/14/27) de UM bin.
int QF_EmitBinVectors(QFCausalFeatures &features, const double tick,
                      const int file_handle, const int k,
                      const bool use_meta, const long virtual_clock,
                      const long wm_mini, const long wm_full) {
   string tracks[4] = {"mini_original", "paired_original",
                       "mini_extended", "paired_extended"};
   int written = 0;
   double obs[];
   ENUM_QF_ABSTAIN ab = features.ObservableFeatures(k, tick, obs);
   if(ab != QF_OK) ArrayResize(obs, 0);
   FileWriteString(file_handle, QF_FormatVectorMeta(
      features, k, "observable", 0, (int)ab, obs, use_meta,
      virtual_clock, wm_mini, wm_full) + "\n");
   written++;
   int side = 0;
   ENUM_QF_ABSTAIN cand = features.Candidate(k, side);
   for(int arm = 0; arm < 4; arm++) {
      double x[];
      ENUM_QF_ABSTAIN a = cand;
      int arm_side = 0;
      if(cand == QF_OK) {
         arm_side = side;
         a = features.ArmFeatures(arm, k, side, x);
         if(a != QF_OK) ArrayResize(x, 0);
      } else {
         ArrayResize(x, 0);
      }
      FileWriteString(file_handle, QF_FormatVectorMeta(
         features, k, tracks[arm], arm_side, (int)a, x, use_meta,
         virtual_clock, wm_mini, wm_full) + "\n");
      written++;
   }
   return written;
}

// Emite a grade completa de bins/tracks (observavel 21 + bracos
// 4/7/14/27) no CSV do comparador Python. Grade completa e
// deterministica; o comparador com --mql5-all-bins confronta o
// universo esperado e reporta os extras da grade. Abstencoes e
// lado vem das funcoes causais originais; nenhum vetor fabricado.
// ATENCAO: pos-ingestao, NAO comprova disponibilidade temporal;
// para isso usar QF_ReadCaptureIncremental (Chat 7749973265).
int QF_EmitAllVectors(QFCausalFeatures &features, const double tick,
                      const int file_handle) {
   int written = 0;
   for(int k = QF_START_SEC; k + 21 < QF_END_SEC; k += 10)
      written += QF_EmitBinVectors(features, tick, file_handle, k,
                                    false, 0, 0, 0);
   return written;
}

struct QFIncrementalStats {
   long emitted_bins;
   long emitted_rows;
   long pending_count;       // sem fechamento nas duas pernas
   long pending_first_k;     // -1 se nenhum
   long late_after_emission; // tick que mutaria bin ja emitido
   long watermark_sec[2];
   long virtual_clock_sec;   // ultimo tick gatilho (relogio virtual)
   long max_delay_after_close_sec;
   long late_for_decision_bins;  // virtual >= k+11
};

// Bin k so fecha p/ emissao com as DUAS pernas observadas >= k+10.
bool QF_CanEmitBin(const long next_k, const long wm_mini,
                   const long wm_full) {
   return (next_k + 21 < QF_END_SEC && wm_mini >= next_k + 10 &&
           wm_full >= next_k + 10);
}

// Fixture sintetica do gate (sem dado real): nº de falhas.
int QF_IncrementalGateSelfTest() {
   int fails = 0;
   if(QF_CanEmitBin(36900, 36909, 36910)) fails++;   // mini nao fechou
   if(QF_CanEmitBin(36900, 36910, 36909)) fails++;   // cheio nao fechou
   if(!QF_CanEmitBin(36900, 36910, 36910)) fails++;  // ambas fecharam
   if(!QF_CanEmitBin(50370, 50380, 50380)) fails++;  // k+21 < END
   if(QF_CanEmitBin(50380, 50390, 50390)) fails++;   // k+21 >= END
   return fails;
}

// Leitura + emissao incremental: ingere tick a tick na ordem do
// arquivo e, apos cada tick, emite em ordem todo bin cujo
// fechamento ja foi observado nas duas pernas. Relogio virtual =
// segundo de sessao do tick gatilho (rotulado na linha; replay de
// captura, nao relogio de parede nem latencia real). from_k = 1º
// bin a emitir (grade [09:15,14:00)). Sem flush: pendentes contados
// em inc, nunca emitidos pos-ingestao. Tick tardio (segundo em bin
// ja emitido) conta e reprova no fim. Mesmas validacoes de
// QF_ReadCapture (schema/rotulo/pin/contagem/volume/regressao).
bool QF_ReadCaptureIncremental(const string filename,
                               QFCausalFeatures &features,
                               QFCaptureStats &stats,
                               const string expected_pin,
                               const double tick, const int out_handle,
                               const int from_k,
                               QFIncrementalStats &inc) {
   inc.emitted_bins = 0; inc.emitted_rows = 0;
   inc.pending_count = 0; inc.pending_first_k = -1;
   inc.late_after_emission = 0;
   inc.watermark_sec[0] = -1; inc.watermark_sec[1] = -1;
   inc.virtual_clock_sec = -1;
   inc.max_delay_after_close_sec = 0; inc.late_for_decision_bins = 0;
   if(from_k < QF_START_SEC || from_k >= QF_END_SEC || (from_k % 10) != 0)
      return false;
   for(int r = 0; r < 2; r++) {
      stats.rows[r] = 0; stats.volume_sum[r] = 0;
      stats.rows_unknown_flags[r] = 0;
      stats.first_time_msc[r] = 0; stats.last_time_msc[r] = 0;
   }
   stats.regressions = 0; stats.parse_errors = 0;
   stats.shift_seconds = 0; stats.session_day = 0;
   stats.capture_pin = ""; stats.label = "";
   long header_rows[2]; header_rows[0] = -1; header_rows[1] = -1;
   long header_volume[2]; header_volume[0] = -1; header_volume[1] = -1;
   bool seen_schema = false, seen_shift = false, seen_day = false;
   long next_k = from_k;

   int handle = FileOpen(filename, FILE_READ | FILE_TXT | FILE_ANSI);
   if(handle == INVALID_HANDLE) return false;
   while(!FileIsEnding(handle)) {
      string line = FileReadString(handle);
      if(StringLen(line) == 0) continue;
      if(StringGetCharacter(line, 0) == '#') {
         if(line == "#qf-capture-v1") seen_schema = true;
         string v;
         v = QF_HeaderValue(line, "label");
         if(v != "") stats.label = v;
         v = QF_HeaderValue(line, "capture_pin");
         if(v != "") stats.capture_pin = v;
         v = QF_HeaderValue(line, "shift_seconds");
         if(v != "") { stats.shift_seconds = StringToInteger(v); seen_shift = true; }
         v = QF_HeaderValue(line, "session_day");
         if(v != "") { stats.session_day = StringToInteger(v); seen_day = true; }
         v = QF_HeaderValue(line, "mini_rows");
         if(v != "") header_rows[QF_MINI] = StringToInteger(v);
         v = QF_HeaderValue(line, "full_rows");
         if(v != "") header_rows[QF_FULL] = StringToInteger(v);
         v = QF_HeaderValue(line, "mini_volume");
         if(v != "") header_volume[QF_MINI] = StringToInteger(v);
         v = QF_HeaderValue(line, "full_volume");
         if(v != "") header_volume[QF_FULL] = StringToInteger(v);
         continue;
      }
      if(StringFind(line, "role,") == 0) continue;
      if(!seen_shift || !seen_day) { stats.parse_errors++; continue; }
      string p[];
      int n = StringSplit(line, ',', p);
      if(n != 10) { stats.parse_errors++; continue; }
      int role = (p[0] == "mini") ? QF_MINI
               : (p[0] == "full") ? QF_FULL : -1;
      if(role < 0) { stats.parse_errors++; continue; }
      long time_    = StringToInteger(p[2]);
      long time_msc = StringToInteger(p[3]);
      double bid    = StringToDouble(p[4]);
      double ask    = StringToDouble(p[5]);
      double last   = StringToDouble(p[6]);
      long volume   = StringToInteger(p[7]);
      double volume_real = StringToDouble(p[8]);
      long flags    = StringToInteger(p[9]);
      if(stats.rows[role] > 0 && time_msc < stats.last_time_msc[role])
         stats.regressions++;
      if(stats.rows[role] == 0) stats.first_time_msc[role] = time_msc;
      stats.last_time_msc[role] = time_msc;
      stats.rows[role]++;
      stats.volume_sum[role] += volume;
      if((flags & ~QF_KNOWN_MASK) != 0) stats.rows_unknown_flags[role]++;
      features.Ingest(role, time_, bid, ask, last, volume, time_msc,
                      flags, volume_real, stats.shift_seconds,
                      stats.session_day);
      // Relogio virtual/watermarks no segundo de sessao declarado.
      long shifted = time_ + stats.shift_seconds;
      long day = (long)MathFloor((double)shifted / 86400.0);
      if(day != stats.session_day) continue;
      long sec = shifted - day * 86400;
      if(sec >= QF_START_SEC && sec < next_k) {
         inc.late_after_emission++;   // mutaria bin ja emitido
         continue;
      }
      if(sec > inc.watermark_sec[role]) inc.watermark_sec[role] = sec;
      while(QF_CanEmitBin(next_k, inc.watermark_sec[QF_MINI],
                          inc.watermark_sec[QF_FULL])) {
         inc.emitted_rows += QF_EmitBinVectors(
            features, tick, out_handle, (int)next_k, true, sec,
            inc.watermark_sec[QF_MINI], inc.watermark_sec[QF_FULL]);
         inc.emitted_bins++;
         inc.virtual_clock_sec = sec;
         long delay = sec - (next_k + 10);
         if(delay > inc.max_delay_after_close_sec)
            inc.max_delay_after_close_sec = delay;
         if(sec >= next_k + 11) inc.late_for_decision_bins++;
         next_k += 10;
      }
   }
   FileClose(handle);
   for(long k = next_k; k + 21 < QF_END_SEC; k += 10) {
      if(inc.pending_first_k < 0) inc.pending_first_k = k;
      inc.pending_count++;
   }
   if(!seen_schema || !seen_shift || !seen_day) return false;
   if(stats.label != "replay_captura_real_offline_nao_backtest_nativo")
      return false;
   if(expected_pin != "" && expected_pin != stats.capture_pin)
      return false;
   if(stats.parse_errors > 0 || stats.regressions > 0) return false;
   if(inc.late_after_emission > 0) return false;
   for(int r = 0; r < 2; r++) {
      if(header_rows[r] < 0 || header_rows[r] != stats.rows[r])
         return false;
      if(header_volume[r] < 0 || header_volume[r] != stats.volume_sum[r])
         return false;
   }
   return true;
}

// Linha de resumo p/ diario/comparador (relogio virtual rotulado).
string QF_FormatIncrementalStats(const QFIncrementalStats &inc) {
   return "incremental,emitted_bins=" + IntegerToString(inc.emitted_bins) +
          ",emitted_rows=" + IntegerToString(inc.emitted_rows) +
          ",pending_count=" + IntegerToString(inc.pending_count) +
          ",pending_first_k=" + IntegerToString(inc.pending_first_k) +
          ",late_after_emission=" +
          IntegerToString(inc.late_after_emission) +
          ",watermark_mini_sec=" +
          IntegerToString(inc.watermark_sec[QF_MINI]) +
          ",watermark_full_sec=" +
          IntegerToString(inc.watermark_sec[QF_FULL]) +
          ",virtual_clock_sec=" + IntegerToString(inc.virtual_clock_sec) +
          ",max_delay_after_close_sec=" +
          IntegerToString(inc.max_delay_after_close_sec) +
          ",late_for_decision_bins=" +
          IntegerToString(inc.late_for_decision_bins) +
          ",mode=incremental_after_bin_close_virtual_clock";
}
//+------------------------------------------------------------------+
