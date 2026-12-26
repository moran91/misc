// recipes.h - edit this file to change spices and recipes, then upload again.
// Amounts are in EIGHTHS of a teaspoon: 1 = 1/8 tsp, 2 = 1/4, 4 = 1/2, 8 = 1 tsp, 24 = 1 tbsp.
// Amounts can also be changed on the screen itself; those changes are remembered.
#pragma once
#include "proto.h"

// Order = motor plugs X, Y, Z1, E0, E1
static const char *const SPICES[NUM_CH] = {"Salt", "Sugar", "Paprika", "Oregano", "Basil"};

struct Recipe { const char *name; uint8_t eighths[NUM_CH]; };

//                        Salt Sugar Paprika Oregano Basil
static const Recipe RECIPES[] = {
  {"Pizza sauce",        { 4,   4,    0,      8,      8 }},
  {"Roast chicken",      { 8,   2,   16,      4,      0 }},
  {"Potato wedges",      { 6,   0,    8,      4,      0 }},
  {"Tomato pasta",       { 6,   2,    0,      4,      8 }},
  {"Greek salad",        { 2,   0,    0,      6,      0 }},
  {"BBQ rub",            { 8,  16,   24,      2,      0 }},
  {"Shakshuka",          { 4,   2,    8,      1,      1 }},
};
static const int NUM_RECIPES = sizeof(RECIPES) / sizeof(RECIPES[0]);
