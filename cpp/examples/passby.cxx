// A river intake with a pass-by rule: each day it takes what it needs, less whatever would have left the reach below
// the pass-by flow the day before. SWAT+ alone can't do this, because the rule depends on flows it hasn't computed
// when it starts.
//
// The rule looks a day back, as a real intake reading yesterday's gage does, so a river that drops overnight can still
// end the day below the pass-by flow. Those days are counted.
//
//     passby <project folder or config.toml> <pass-by flow, m3/s> <demand, m3/s>

#include <algorithm>
#include <cstdlib>
#include <exception>
#include <iostream>

#include <swatplus_bmi.hxx>

int main(int argc, char** argv) {
  if (argc != 4) {
    std::cerr << "passby <project folder or config.toml> <pass-by flow, m3/s> <demand, m3/s>\n";
    return 2;
  }
  const double pass_by = std::atof(argv[2]), demand = std::atof(argv[3]);
  // A set volume out of the reach: a loss (negative) on its exchange, which SWAT+ takes from the day's outflow, no more
  // than is there. A share of the outflow (channel_water__outflow_taken_fraction) would take more on a rising river.
  const char* exchange = "channel_water__groundwater_exchange_volume_flow_rate";
  int reach = 0;   // the first channel
  try {
    swatplus_bmi::SwatPlusBmi swat;
    swat.Initialize(argv[1]);

    double flow = 0, taken = 0, volume = 0, most = 0;
    int days = 0, cut = 0, below = 0;
    while (swat.GetCurrentTime() < swat.GetEndTime()) {
      // yesterday's flow, had nothing been taken, decides what may be taken today
      const double take = std::clamp(flow + taken - pass_by, 0.0, demand);
      if (take < demand) ++cut;
      double loss = -take;
      swat.SetValueAtIndices(exchange, &reach, 1, &loss);
      swat.Update();
      swat.GetValueAtIndices("channel_exit_water_x-section__volume_flow_rate", &flow, &reach, 1);
      swat.GetValueAtIndices(exchange, &loss, &reach, 1);   // what was really taken
      taken = -loss;
      volume += taken * 86400;
      most = std::max(most, taken);
      if (taken > 0 && flow < pass_by) ++below;
      ++days;
    }
    swat.Finalize();
    std::cout << days << " days: took " << volume << " m3 of " << demand * 86400 * days << " m3 wanted, at most "
              << most << " m3/s in a day\ncut back on " << cut << " days; " << below
              << " days ended below the pass-by flow with water taken\n";
  } catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
  }
}
