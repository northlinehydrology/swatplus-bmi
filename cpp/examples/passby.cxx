// A river intake that keeps a pass-by flow: each day it takes what it needs, but never so much that the reach would
// have been left below the pass-by flow the day before. SWAT+ alone can't do this, because the rule depends on flows
// it hasn't computed when it starts.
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
  int reach = 0;   // the first channel
  try {
    swatplus_bmi::SwatPlusBmi swat;
    swat.Initialize(argv[1]);

    double flow = 0, taken = 0, volume = 0;
    int days = 0, cut = 0;
    while (swat.GetCurrentTime() < swat.GetEndTime()) {
      // yesterday's flow decides today's share of the reach's outflow
      const double natural = flow + taken;
      const double take = std::clamp(natural - pass_by, 0.0, demand);
      double share = natural > 0 ? take / natural : 0;
      if (take < demand) ++cut;
      swat.SetValueAtIndices("channel_water__outflow_taken_fraction", &reach, 1, &share);
      swat.Update();
      swat.GetValueAtIndices("channel_exit_water_x-section__volume_flow_rate", &flow, &reach, 1);
      swat.GetValueAtIndices("channel_water__outflow_taken_volume_flow_rate", &taken, &reach, 1);
      volume += taken * 86400;
      ++days;
    }
    swat.Finalize();
    std::cout << days << " days: took " << volume << " m3 of " << demand * 86400 * days << " m3 wanted; cut back on "
              << cut << " days\n";
  } catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
  }
}
