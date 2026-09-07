export interface GreetingOptions {
  excited: boolean;
}

export const formatGreeting = (name: string): string => `Hello ${name}`;
